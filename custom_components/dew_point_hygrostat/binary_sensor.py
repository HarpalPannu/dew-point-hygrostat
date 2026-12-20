"""Binary sensor platform for Dew Point Hygrostat low-water alerting."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DewPointHygrostatConfigEntry
from .controller import DewPointController


async def async_setup_entry(
    hass,
    entry: DewPointHygrostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dew Point Hygrostat low water binary sensor entity."""
    controller = entry.runtime_data
    if controller.tank_tracking_enabled:
        async_add_entities([DewPointLowWaterBinarySensor(controller, entry.entry_id)])


class DewPointLowWaterBinarySensor(BinarySensorEntity):
    """Binary sensor turning ON when remaining water falls to threshold or lower."""

    _attr_has_entity_name = True
    _attr_translation_key = "low_water"
    _attr_name = "Low water"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:water-alert"
    _attr_should_poll = False

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{entry_id}_low_water"
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.low_water_entity_id = self.entity_id
        self.async_on_remove(self._controller.register_listener(self._handle_update))
        self._controller.notify_listeners()

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._controller.is_low_water
