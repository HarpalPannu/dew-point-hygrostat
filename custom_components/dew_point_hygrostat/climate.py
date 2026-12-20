"""Primary climate dial platform controlling dew point directly in °C / °F."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_TENTHS, UnitOfTemperature
from homeassistant.core import callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import DewPointHygrostatConfigEntry
from .const import (
    ATTR_CONTROL_MODE,
    ATTR_CURRENT_DEW_POINT,
    ATTR_DEW_POINT_STEP,
    ATTR_DEW_POINT_UNIT,
    ATTR_DRY_TOLERANCE,
    ATTR_HUMIDIFIER_STATE,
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
    ATTR_TARGET_HUMIDITY,
    ATTR_TARGET_HUMIDITY_ENTITY_ID,
    ATTR_TARGET_SENSOR,
    ATTR_WATER_HOURS_LEFT,
    ATTR_WATER_HOURS_LEFT_ENTITY_ID,
    ATTR_WATER_LEVEL,
    ATTR_WATER_LEVEL_ENTITY_ID,
    ATTR_WET_TOLERANCE,
)
from .controller import DewPointController


async def async_setup_entry(
    hass,
    entry: DewPointHygrostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dew Point Hygrostat primary °C / °F climate entity."""
    async_add_entities([DewPointClimateEntity(entry.runtime_data, entry.entry_id)])


class DewPointClimateEntity(ClimateEntity, RestoreEntity):
    """Single native HA dial displaying and controlling target dew point in °C / °F."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_icon = "mdi:air-humidifier"
    _attr_precision = PRECISION_TENTHS
    _attr_should_poll = False

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{entry_id}_climate"
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.climate_entity_id = self.entity_id
        last_state = await self.async_get_last_state()
        self._controller.restore_state(last_state)
        self.async_on_remove(self._controller.register_listener(self._handle_update))
        self._controller.notify_listeners()

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_temperature_unit(self) -> str:
        if "f" in self._controller.dew_point_unit.lower():
            return UnitOfTemperature.FAHRENHEIT
        return UnitOfTemperature.CELSIUS

    @property
    def min_temp(self) -> float:
        return self._controller.min_dew_point

    @property
    def max_temp(self) -> float:
        return self._controller.max_dew_point

    @property
    def target_temperature_step(self) -> float:
        return self._controller.dew_point_step

    @property
    def native_current_temperature(self) -> float | None:
        dp = self._controller.current_dew_point
        return round(dp, 1) if dp is not None else None

    @property
    def native_target_temperature(self) -> float:
        return self._controller.target_dew_point

    @property
    def current_humidity(self) -> int | None:
        rh = self._controller.current_humidity
        return round(rh) if rh is not None else None

    @property
    def hvac_modes(self) -> list[HVACMode]:
        if self._controller.device_class_str == "dehumidifier":
            return [HVACMode.OFF, HVACMode.DRY]
        return [HVACMode.OFF, HVACMode.AUTO]

    @property
    def hvac_mode(self) -> HVACMode:
        if not self._controller.is_on:
            return HVACMode.OFF
        return HVACMode.DRY if self._controller.device_class_str == "dehumidifier" else HVACMode.AUTO

    @property
    def hvac_action(self) -> HVACAction | None:
        if not self._controller.is_on:
            return HVACAction.OFF
        if self._controller.switch_is_on:
            if self._controller.device_class_str == "dehumidifier":
                return HVACAction.DRYING
            return None
        return HVACAction.IDLE

    @property
    def supported_features(self) -> ClimateEntityFeature:
        features = (
            ClimateEntityFeature.TARGET_TEMPERATURE
            | ClimateEntityFeature.TURN_ON
            | ClimateEntityFeature.TURN_OFF
        )
        if self._controller.presets:
            features |= ClimateEntityFeature.PRESET_MODE
        return features

    @property
    def preset_modes(self) -> list[str] | None:
        modes = self._controller.available_modes
        return modes if modes else None

    @property
    def preset_mode(self) -> str | None:
        return self._controller.mode if self._controller.presets else None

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
            ATTR_HUMIDIFIER_STATE: c.humidifier_state,
            ATTR_TANK_TRACKING_ENABLED: c.tank_tracking_enabled,
        }
        if c.target_humidity_pct is not None:
            attrs[ATTR_TARGET_HUMIDITY] = c.target_humidity_pct
        if c.target_humidity_entity_id is not None:
            attrs[ATTR_TARGET_HUMIDITY_ENTITY_ID] = c.target_humidity_entity_id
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

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temp = kwargs.get(ATTR_TEMPERATURE)
        if temp is not None:
            await self._controller.async_set_target_dew_point(float(temp))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self._controller.async_turn_off()
        else:
            await self._controller.async_turn_on()

    async def async_turn_on(self) -> None:
        await self._controller.async_turn_on()

    async def async_turn_off(self) -> None:
        await self._controller.async_turn_off()

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        await self._controller.async_set_mode(preset_mode)
