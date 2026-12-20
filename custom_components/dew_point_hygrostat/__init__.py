"""The Dew Point Hygrostat integration."""

from __future__ import annotations

import logging
from typing import TypeAlias

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import ATTR_DEW_POINT, DOMAIN, PLATFORMS, SERVICE_SET_TARGET_DEW_POINT
from .controller import DewPointController

_LOGGER = logging.getLogger(__name__)

DewPointHygrostatConfigEntry: TypeAlias = ConfigEntry[DewPointController]

_SERVICE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Required(ATTR_DEW_POINT): vol.Coerce(float),
    }
)


async def async_setup(hass: HomeAssistant, _config: dict) -> bool:
    """Register domain services once for Dew Point Hygrostat."""
    async def _async_handle_set_target_dew_point(call: ServiceCall) -> None:
        target_ids: list[str] = call.data.get(ATTR_ENTITY_ID, [])
        dp_value: float = float(call.data[ATTR_DEW_POINT])

        for entry in hass.config_entries.async_entries(DOMAIN):
            controller = getattr(entry, "runtime_data", None)
            if controller is None:
                continue
            if not target_ids or controller.humidifier_entity_id in target_ids or controller.target_number_entity_id in target_ids:
                await controller.async_set_target_dew_point(dp_value)

    if not hass.services.has_service(DOMAIN, SERVICE_SET_TARGET_DEW_POINT):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_TARGET_DEW_POINT,
            _async_handle_set_target_dew_point,
            schema=_SERVICE_SCHEMA,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DewPointHygrostatConfigEntry) -> bool:
    """Set up Dew Point Hygrostat from a config entry."""
    controller = DewPointController(hass, entry)
    entry.runtime_data = controller

    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def _async_start_controller(_event: Event | None = None) -> None:
        await controller.async_start()

    if hass.state is CoreState.running:
        await _async_start_controller()
    else:
        entry.async_on_unload(
            hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _async_start_controller)
        )
        # Ensure RESTORE state values are reflected in entity attributes immediately
        controller.notify_listeners()

    return True


async def async_unload_entry(hass: HomeAssistant, entry: DewPointHygrostatConfigEntry) -> bool:
    """Unload a Dew Point Hygrostat config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    controller = getattr(entry, "runtime_data", None)
    if controller is not None:
        await controller.async_cleanup()
    return unloaded


async def _async_reload_entry(hass: HomeAssistant, entry: DewPointHygrostatConfigEntry) -> None:
    """Reload integration when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)
