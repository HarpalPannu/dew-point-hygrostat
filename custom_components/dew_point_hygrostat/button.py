"""Button platform for resetting built-in Dew Point Hygrostat water tank tracking."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DewPointHygrostatConfigEntry
from .controller import DewPointController


async def async_setup_entry(
    hass,
    entry: DewPointHygrostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dew Point Hygrostat reset water tank button entity."""
    controller = entry.runtime_data
    if controller.tank_tracking_enabled:
        async_add_entities([DewPointResetTankButton(controller, entry.entry_id)])


class DewPointResetTankButton(ButtonEntity):
    """Button pressing refills the tracked water tank counter."""

    _attr_has_entity_name = True
    _attr_translation_key = "reset_water_tank"
    _attr_name = "Reset water tank"
    _attr_icon = "mdi:water-sync"
    _attr_should_poll = False

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{entry_id}_reset_water_tank"
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.reset_tank_button_entity_id = self.entity_id
        self._controller.notify_listeners()

    async def async_press(self) -> None:
        """Reset water tank runtime counter and record refill timestamp."""
        await self._controller.async_reset_water_tank()
