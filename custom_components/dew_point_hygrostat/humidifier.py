"""Humidifier platform for Dew Point Hygrostat."""

from __future__ import annotations

from typing import Any

from homeassistant.components.humidifier import (
    HumidifierAction,
    HumidifierDeviceClass,
    HumidifierEntity,
    HumidifierEntityFeature,
)
from homeassistant.core import callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import DewPointHygrostatConfigEntry
from .const import (
    ATTR_CLIMATE_ENTITY_ID,
    ATTR_CONTROL_MODE,
    ATTR_CURRENT_DEW_POINT,
    ATTR_DEW_POINT_STEP,
    ATTR_DEW_POINT_UNIT,
    ATTR_DRY_TOLERANCE,
    ATTR_HUMIDIFIER_SWITCH,
    ATTR_LAST_REFILL,
    ATTR_LAST_REFILL_ENTITY_ID,
    ATTR_LOW_WATER,
    ATTR_LOW_WATER_ENTITY_ID,
    ATTR_MAX_DEW_POINT,
    ATTR_MIN_DEW_POINT,
    ATTR_RESET_TANK_BUTTON_ENTITY_ID,
    ATTR_SAVED_TARGET_DEW_POINT,
    ATTR_TANK_CAPACITY_ENTITY_ID,
    ATTR_TANK_CAPACITY_HOURS,
    ATTR_TANK_RUNTIME_ENTITY_ID,
    ATTR_TANK_RUNTIME_HOURS,
    ATTR_TANK_TRACKING_ENABLED,
    ATTR_TARGET_DEW_POINT,
    ATTR_TARGET_DEW_POINT_ENTITY_ID,
    ATTR_TARGET_SENSOR,
    ATTR_WATER_HOURS_LEFT,
    ATTR_WATER_HOURS_LEFT_ENTITY_ID,
    ATTR_WATER_LEVEL,
    ATTR_WATER_LEVEL_ENTITY_ID,
    ATTR_WET_TOLERANCE,
)
from .controller import (
    DewPointController,
    clamp,
    from_celsius,
    magnus_dew_point_from_rh,
    magnus_rh_from_dew_point,
    to_celsius,
)


async def async_setup_entry(
    hass,
    entry: DewPointHygrostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dew Point Hygrostat humidifier entity."""
    async_add_entities([DewPointHygrostatEntity(entry.runtime_data, entry.entry_id)])


class DewPointHygrostatEntity(HumidifierEntity, RestoreEntity):
    """Humidifier entity driven by a dew point sensor instead of RH%."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_should_poll = False

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{entry_id}_humidifier"
        self._attr_device_info = controller.device_info
        self._attr_device_class = (
            HumidifierDeviceClass.DEHUMIDIFIER
            if controller.device_class_str == "dehumidifier"
            else HumidifierDeviceClass.HUMIDIFIER
        )

    async def async_added_to_hass(self) -> None:
        """Restore prior state and subscribe to controller updates."""
        await super().async_added_to_hass()
        self._controller.humidifier_entity_id = self.entity_id
        last_state = await self.async_get_last_state()
        self._controller.restore_state(last_state)
        self.async_on_remove(self._controller.register_listener(self._handle_update))
        self.async_write_ha_state()

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    def _uses_temp_rh_bridge(self) -> bool:
        return (
            self._controller.temperature_sensor is not None
            and self._controller.current_temperature is not None
        )

    @property
    def is_on(self) -> bool:
        return self._controller.is_on

    @property
    def action(self) -> HumidifierAction:
        if not self._controller.is_on:
            return HumidifierAction.OFF
        if self._controller.switch_is_on:
            return (
                HumidifierAction.DRYING
                if self._controller.device_class_str == "dehumidifier"
                else HumidifierAction.HUMIDIFYING
            )
        return HumidifierAction.IDLE

    @property
    def supported_features(self) -> HumidifierEntityFeature:
        if self._controller.presets:
            return HumidifierEntityFeature.MODES
        return HumidifierEntityFeature(0)

    @property
    def available_modes(self) -> list[str] | None:
        modes = self._controller.available_modes
        return modes if modes else None

    @property
    def mode(self) -> str | None:
        return self._controller.mode if self._controller.presets else None

    @property
    def min_humidity(self) -> float:
        if self._uses_temp_rh_bridge():
            return 10.0
        return self._controller.min_dew_point

    @property
    def max_humidity(self) -> float:
        if self._uses_temp_rh_bridge():
            return 95.0
        return self._controller.max_dew_point

    @property
    def current_humidity(self) -> float | None:
        c = self._controller
        if self._uses_temp_rh_bridge():
            if c.current_humidity is not None:
                return round(c.current_humidity, 1)
            if c.current_dew_point is not None and c.current_temperature is not None:
                dp_c = to_celsius(c.current_dew_point, c.dew_point_unit)
                t_c = to_celsius(c.current_temperature, c.temperature_unit)
                return round(magnus_rh_from_dew_point(dp_c, t_c), 1)
        return round(c.current_dew_point, 2) if c.current_dew_point is not None else None

    @property
    def target_humidity(self) -> float | None:
        c = self._controller
        if self._uses_temp_rh_bridge() and c.current_temperature is not None:
            dp_c = to_celsius(c.target_dew_point, c.dew_point_unit)
            t_c = to_celsius(c.current_temperature, c.temperature_unit)
            return float(round(clamp(magnus_rh_from_dew_point(dp_c, t_c), 10.0, 95.0)))
        return c.target_dew_point

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self._controller
        attrs: dict[str, Any] = {
            ATTR_CONTROL_MODE: "dew_point",
            ATTR_CURRENT_DEW_POINT: round(c.current_dew_point, 2) if c.current_dew_point is not None else None,
            ATTR_TARGET_DEW_POINT: c.target_dew_point,
            ATTR_MIN_DEW_POINT: c.min_dew_point,
            ATTR_MAX_DEW_POINT: c.max_dew_point,
            ATTR_DEW_POINT_STEP: c.dew_point_step,
            ATTR_DEW_POINT_UNIT: c.dew_point_unit,
            ATTR_DRY_TOLERANCE: c.dry_tolerance,
            ATTR_WET_TOLERANCE: c.wet_tolerance,
            ATTR_TARGET_SENSOR: c.target_sensor,
            ATTR_HUMIDIFIER_SWITCH: c.switch_entity_id,
            ATTR_TARGET_DEW_POINT_ENTITY_ID: c.target_number_entity_id,
            ATTR_CLIMATE_ENTITY_ID: c.climate_entity_id,
            ATTR_TANK_TRACKING_ENABLED: c.tank_tracking_enabled,
        }
        if c.tank_tracking_enabled:
            attrs.update(
                {
                    ATTR_WATER_LEVEL: c.water_level_pct,
                    ATTR_WATER_HOURS_LEFT: c.water_hours_left,
                    ATTR_TANK_RUNTIME_HOURS: c.tank_runtime_hours,
                    ATTR_TANK_CAPACITY_HOURS: c.tank_capacity_hours,
                    ATTR_LAST_REFILL: c.last_refill.isoformat() if c.last_refill is not None else None,
                    ATTR_LOW_WATER: c.is_low_water,
                    ATTR_WATER_LEVEL_ENTITY_ID: c.water_level_entity_id,
                    ATTR_WATER_HOURS_LEFT_ENTITY_ID: c.water_hours_left_entity_id,
                    ATTR_TANK_RUNTIME_ENTITY_ID: c.tank_runtime_entity_id,
                    ATTR_TANK_CAPACITY_ENTITY_ID: c.tank_capacity_entity_id,
                    ATTR_LAST_REFILL_ENTITY_ID: c.last_refill_entity_id,
                    ATTR_RESET_TANK_BUTTON_ENTITY_ID: c.reset_tank_button_entity_id,
                    ATTR_LOW_WATER_ENTITY_ID: c.low_water_entity_id,
                }
            )
        if c.saved_target_dew_point is not None:
            attrs[ATTR_SAVED_TARGET_DEW_POINT] = c.saved_target_dew_point
        return attrs

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._controller.async_turn_on()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._controller.async_turn_off()

    async def async_set_humidity(self, humidity: int) -> None:
        c = self._controller
        if self._uses_temp_rh_bridge() and c.current_temperature is not None:
            t_c = to_celsius(c.current_temperature, c.temperature_unit)
            dp_c = magnus_dew_point_from_rh(float(humidity), t_c)
            dp = from_celsius(dp_c, c.dew_point_unit)
            await c.async_set_target_dew_point(dp)
            return
        await c.async_set_target_dew_point(float(humidity))

    async def async_set_mode(self, mode: str) -> None:
        await self._controller.async_set_mode(mode)
