"""Sensor platform for Dew Point Hygrostat delta and water tank telemetry."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DewPointHygrostatConfigEntry
from .controller import DewPointController


async def async_setup_entry(
    hass,
    entry: DewPointHygrostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dew Point Hygrostat sensors."""
    controller = entry.runtime_data
    entities: list[SensorEntity] = [DewPointDeltaSensor(controller, entry.entry_id)]
    if controller.temperature_sensor is not None:
        entities.append(DewPointTargetHumiditySensor(controller, entry.entry_id))
    if controller.tank_tracking_enabled:
        entities.extend(
            [
                DewPointWaterLevelSensor(controller, entry.entry_id),
                DewPointWaterHoursLeftSensor(controller, entry.entry_id),
                DewPointTankRuntimeSensor(controller, entry.entry_id),
                DewPointLastRefillSensor(controller, entry.entry_id),
            ]
        )
    async_add_entities(entities)


class _BaseDewPointSensor(SensorEntity):
    """Shared base class subscribing sensor entities to DewPointController updates."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, controller: DewPointController, unique_id: str) -> None:
        self._controller = controller
        self._attr_unique_id = unique_id
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._controller.register_listener(self._handle_update))

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class DewPointDeltaSensor(_BaseDewPointSensor):
    """Reports signed dew point difference (current_dew_point - target_dew_point)."""

    _attr_translation_key = "dew_point_delta"
    _attr_name = "Dew point delta"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_device_class = getattr(SensorDeviceClass, "TEMPERATURE_DELTA", None)
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:delta"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        super().__init__(controller, f"{entry_id}_dew_point_delta")

    @property
    def native_unit_of_measurement(self) -> str:
        return self._controller.dew_point_unit

    @property
    def native_value(self) -> float | None:
        c = self._controller
        if c.current_dew_point is None:
            return None
        return round(c.current_dew_point - c.target_dew_point, 2)


class DewPointTargetHumiditySensor(_BaseDewPointSensor):
    """Reports equivalent target relative humidity (%) at current room temperature."""

    _attr_translation_key = "target_humidity"
    _attr_name = "Target humidity"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_device_class = SensorDeviceClass.HUMIDITY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:water-percent"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        super().__init__(controller, f"{entry_id}_target_humidity")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.target_humidity_entity_id = self.entity_id
        self._controller.notify_listeners()

    @property
    def native_value(self) -> float | None:
        return self._controller.target_humidity_pct

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        c = self._controller
        return {
            "target_dew_point": c.target_dew_point,
            "dew_point_unit": c.dew_point_unit,
            "current_temperature": c.current_temperature,
            "temperature_unit": c.temperature_unit,
        }


class DewPointWaterLevelSensor(_BaseDewPointSensor):
    """Reports estimated remaining water percentage (0-100%)."""

    _attr_translation_key = "water_level"
    _attr_name = "Water level"
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0
    _attr_icon = "mdi:water-percent"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        super().__init__(controller, f"{entry_id}_water_level")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.water_level_entity_id = self.entity_id
        self._controller.notify_listeners()

    @property
    def native_value(self) -> int:
        return self._controller.water_level_pct


class DewPointWaterHoursLeftSensor(_BaseDewPointSensor):
    """Reports estimated remaining water tank runtime in hours."""

    _attr_translation_key = "water_hours_left"
    _attr_name = "Water hours left"
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:clock-end"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        super().__init__(controller, f"{entry_id}_water_hours_left")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.water_hours_left_entity_id = self.entity_id
        self._controller.notify_listeners()

    @property
    def native_value(self) -> float:
        return self._controller.water_hours_left


class DewPointTankRuntimeSensor(_BaseDewPointSensor):
    """Reports cumulative runtime hours since the last water tank refill."""

    _attr_translation_key = "tank_runtime"
    _attr_name = "Tank runtime"
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2
    _attr_icon = "mdi:clock-outline"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        super().__init__(controller, f"{entry_id}_tank_runtime")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.tank_runtime_entity_id = self.entity_id
        self._controller.notify_listeners()

    @property
    def native_value(self) -> float:
        return self._controller.tank_runtime_hours


class DewPointLastRefillSensor(_BaseDewPointSensor):
    """Reports timestamp of the most recent water tank refill."""

    _attr_translation_key = "last_refill"
    _attr_name = "Last refill"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:water-sync"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        super().__init__(controller, f"{entry_id}_last_refill")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.last_refill_entity_id = self.entity_id
        self._controller.notify_listeners()

    @property
    def native_value(self) -> datetime | None:
        return self._controller.last_refill
