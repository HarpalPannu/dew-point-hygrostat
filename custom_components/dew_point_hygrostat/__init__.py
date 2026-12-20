"""The Dew Point Hygrostat integration."""

from __future__ import annotations

import logging
from typing import TypeAlias

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_ENTITY_ID, EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, Event, HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv

from .const import (
    ATTR_CAPACITY_HOURS,
    ATTR_DEW_POINT,
    ATTR_LAST_REFILL,
    ATTR_RUNTIME_HOURS,
    DOMAIN,
    PLATFORMS,
    SERVICE_RESET_WATER_TANK,
    SERVICE_SET_TANK_STATE,
    SERVICE_SET_TARGET_DEW_POINT,
)
from .controller import DewPointController

_LOGGER = logging.getLogger(__name__)

DewPointHygrostatConfigEntry: TypeAlias = ConfigEntry[DewPointController]

_SERVICE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Required(ATTR_DEW_POINT): vol.Coerce(float),
    }
)

_RESET_TANK_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
    }
)

_SET_TANK_STATE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional(ATTR_RUNTIME_HOURS): vol.All(vol.Coerce(float), vol.Range(min=0.0, max=1000.0)),
        vol.Optional(ATTR_LAST_REFILL): cv.string,
        vol.Optional(ATTR_CAPACITY_HOURS): vol.All(vol.Coerce(float), vol.Range(min=1.0, max=72.0)),
    }
)


def _matching_controllers(hass: HomeAssistant, target_ids: list[str]) -> list[DewPointController]:
    """Return controllers matching target_ids (or all controllers if empty)."""
    matches: list[DewPointController] = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        controller = getattr(entry, "runtime_data", None)
        if controller is None:
            continue
        owned = {
            controller.humidifier_entity_id,
            controller.climate_entity_id,
            controller.target_number_entity_id,
            controller.target_humidity_entity_id,
            controller.tank_capacity_entity_id,
            controller.reset_tank_button_entity_id,
            controller.water_level_entity_id,
            controller.water_hours_left_entity_id,
            controller.tank_runtime_entity_id,
            controller.last_refill_entity_id,
            controller.low_water_entity_id,
        }
        if not target_ids or any(tid in owned for tid in target_ids):
            matches.append(controller)
    return matches


async def async_setup(hass: HomeAssistant, _config: dict) -> bool:
    """Register domain services once for Dew Point Hygrostat."""
    async def _async_handle_set_target_dew_point(call: ServiceCall) -> None:
        target_ids: list[str] = call.data.get(ATTR_ENTITY_ID, [])
        dp_value: float = float(call.data[ATTR_DEW_POINT])
        for controller in _matching_controllers(hass, target_ids):
            await controller.async_set_target_dew_point(dp_value)

    async def _async_handle_reset_water_tank(call: ServiceCall) -> None:
        target_ids: list[str] = call.data.get(ATTR_ENTITY_ID, [])
        for controller in _matching_controllers(hass, target_ids):
            await controller.async_reset_water_tank()

    async def _async_handle_set_tank_state(call: ServiceCall) -> None:
        target_ids: list[str] = call.data.get(ATTR_ENTITY_ID, [])
        runtime_hours = call.data.get(ATTR_RUNTIME_HOURS)
        last_refill = call.data.get(ATTR_LAST_REFILL)
        capacity_hours = call.data.get(ATTR_CAPACITY_HOURS)
        for controller in _matching_controllers(hass, target_ids):
            await controller.async_set_tank_state(
                runtime_hours=float(runtime_hours) if runtime_hours is not None else None,
                last_refill=last_refill,
                capacity_hours=float(capacity_hours) if capacity_hours is not None else None,
            )

    if not hass.services.has_service(DOMAIN, SERVICE_SET_TARGET_DEW_POINT):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_TARGET_DEW_POINT,
            _async_handle_set_target_dew_point,
            schema=_SERVICE_SCHEMA,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_RESET_WATER_TANK):
        hass.services.async_register(
            DOMAIN,
            SERVICE_RESET_WATER_TANK,
            _async_handle_reset_water_tank,
            schema=_RESET_TANK_SCHEMA,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_SET_TANK_STATE):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_TANK_STATE,
            _async_handle_set_tank_state,
            schema=_SET_TANK_STATE_SCHEMA,
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: DewPointHygrostatConfigEntry) -> bool:
    """Set up Dew Point Hygrostat from a config entry."""
    controller = DewPointController(hass, entry)
    entry.runtime_data = controller
    await controller.async_load_storage()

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
