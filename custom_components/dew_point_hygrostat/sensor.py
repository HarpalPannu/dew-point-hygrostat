"""Diagnostic delta sensor for Dew Point Hygrostat."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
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
    """Set up Dew Point Hygrostat delta sensor."""
    async_add_entities([DewPointDeltaSensor(entry.runtime_data, entry.entry_id)])


class DewPointDeltaSensor(SensorEntity):
    """Reports signed dew point difference (current_dew_point - target_dew_point)."""

    _attr_has_entity_name = True
    _attr_translation_key = "dew_point_delta"
    _attr_name = "Dew point delta"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_device_class = getattr(SensorDeviceClass, "TEMPERATURE_DELTA", None)
    _attr_suggested_display_precision = 1
    _attr_should_poll = False
    _attr_icon = "mdi:delta"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{entry_id}_dew_point_delta"
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._controller.register_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_unit_of_measurement(self) -> str:
        return self._controller.dew_point_unit

    @property
    def native_value(self) -> float | None:
        c = self._controller
        if c.current_dew_point is None:
            return None
        return round(c.current_dew_point - c.target_dew_point, 2)
