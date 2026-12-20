"""Config flow and options flow for Dew Point Hygrostat."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_DEVICE_CLASS,
    CONF_DEW_POINT_STEP,
    CONF_DRY_TOLERANCE,
    CONF_ENABLE_TANK_TRACKING,
    CONF_HUMIDIFIER,
    CONF_HUMIDITY_SENSOR,
    CONF_KEEP_ALIVE,
    CONF_LOW_WATER_THRESHOLD,
    CONF_MAX_DEW_POINT,
    CONF_MIN_CYCLE_DURATION,
    CONF_MIN_DEW_POINT,
    CONF_SENSOR_STALE_DURATION,
    CONF_TANK_CAPACITY_HOURS,
    CONF_TARGET_DEW_POINT,
    CONF_TARGET_SENSOR,
    CONF_TEMPERATURE_SENSOR,
    CONF_WET_TOLERANCE,
    DEFAULT_DEVICE_CLASS,
    DEFAULT_DEW_POINT_STEP,
    DEFAULT_DRY_TOLERANCE,
    DEFAULT_LOW_WATER_THRESHOLD,
    DEFAULT_MAX_DEW_POINT,
    DEFAULT_MIN_DEW_POINT,
    DEFAULT_NAME,
    DEFAULT_TANK_CAPACITY_HOURS,
    DEFAULT_TARGET_DEW_POINT,
    DEFAULT_WET_TOLERANCE,
    DOMAIN,
    MAX_TANK_CAPACITY_HOURS,
    MIN_TANK_CAPACITY_HOURS,
    PRESET_MODES,
    STEP_TANK_CAPACITY_HOURS,
)

_OPTIONAL_CLEARABLE = (
    CONF_MIN_CYCLE_DURATION,
    CONF_KEEP_ALIVE,
    CONF_SENSOR_STALE_DURATION,
    CONF_HUMIDITY_SENSOR,
    CONF_TEMPERATURE_SENSOR,
    *PRESET_MODES.values(),
    "comfort_dew_point",
    "home_dew_point",
    "sleep_dew_point",
    "eco_dew_point",
    "boost_dew_point",
)


def _validate_bounds(user_input: dict[str, Any]) -> dict[str, str]:
    """Validate min/max/target bounds for config & options flows."""
    errors: dict[str, str] = {}
    min_dp = float(user_input.get(CONF_MIN_DEW_POINT, DEFAULT_MIN_DEW_POINT))
    max_dp = float(user_input.get(CONF_MAX_DEW_POINT, DEFAULT_MAX_DEW_POINT))
    if min_dp >= max_dp:
        errors["base"] = "invalid_range"
        return errors

    if CONF_TARGET_DEW_POINT in user_input:
        target_dp = float(user_input[CONF_TARGET_DEW_POINT])
        if target_dp < min_dp or target_dp > max_dp:
            errors[CONF_TARGET_DEW_POINT] = "target_out_of_range"
            return errors

    for key in PRESET_MODES.values():
        val = user_input.get(key)
        if val is not None and val != "":
            pval = float(val)
            if pval < min_dp or pval > max_dp:
                errors[key] = "target_out_of_range"
                return errors

    return errors


def _build_tuning_fields(defaults: dict[str, Any], include_target: bool) -> dict[Any, Any]:
    """Build shared tunable threshold/range/timer schema entries."""
    fields: dict[Any, Any] = {}
    dp_box = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=-20.0,
            max=40.0,
            step=0.1,
            unit_of_measurement="°",
            mode=selector.NumberSelectorMode.BOX,
        )
    )
    if include_target:
        fields[
            vol.Required(
                CONF_TARGET_DEW_POINT,
                default=defaults.get(CONF_TARGET_DEW_POINT, DEFAULT_TARGET_DEW_POINT),
            )
        ] = dp_box

    fields[
        vol.Required(
            CONF_MIN_DEW_POINT,
            default=defaults.get(CONF_MIN_DEW_POINT, DEFAULT_MIN_DEW_POINT),
        )
    ] = dp_box
    fields[
        vol.Required(
            CONF_MAX_DEW_POINT,
            default=defaults.get(CONF_MAX_DEW_POINT, DEFAULT_MAX_DEW_POINT),
        )
    ] = dp_box
    fields[
        vol.Required(
            CONF_DEW_POINT_STEP,
            default=defaults.get(CONF_DEW_POINT_STEP, DEFAULT_DEW_POINT_STEP),
        )
    ] = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0.1,
            max=5.0,
            step=0.1,
            unit_of_measurement="°",
            mode=selector.NumberSelectorMode.BOX,
        )
    )
    tol_box = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=0.0,
            max=15.0,
            step=0.1,
            unit_of_measurement="°",
            mode=selector.NumberSelectorMode.BOX,
        )
    )
    fields[vol.Required(CONF_DRY_TOLERANCE, default=defaults.get(CONF_DRY_TOLERANCE, DEFAULT_DRY_TOLERANCE))] = tol_box
    fields[vol.Required(CONF_WET_TOLERANCE, default=defaults.get(CONF_WET_TOLERANCE, DEFAULT_WET_TOLERANCE))] = tol_box

    dur_sel = selector.DurationSelector(selector.DurationSelectorConfig(enable_day=False))
    fields[vol.Optional(CONF_MIN_CYCLE_DURATION)] = dur_sel
    fields[vol.Optional(CONF_KEEP_ALIVE)] = dur_sel
    fields[vol.Optional(CONF_SENSOR_STALE_DURATION)] = dur_sel

    sensor_sel = selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor"))
    fields[vol.Optional(CONF_HUMIDITY_SENSOR)] = sensor_sel
    fields[vol.Optional(CONF_TEMPERATURE_SENSOR)] = sensor_sel

    default_tank_enabled = defaults.get(CONF_ENABLE_TANK_TRACKING)
    if default_tank_enabled is None:
        default_tank_enabled = defaults.get(CONF_DEVICE_CLASS, DEFAULT_DEVICE_CLASS) == "humidifier"
    fields[vol.Required(CONF_ENABLE_TANK_TRACKING, default=bool(default_tank_enabled))] = (
        selector.BooleanSelector()
    )
    fields[
        vol.Required(
            CONF_TANK_CAPACITY_HOURS,
            default=defaults.get(CONF_TANK_CAPACITY_HOURS, DEFAULT_TANK_CAPACITY_HOURS),
        )
    ] = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=MIN_TANK_CAPACITY_HOURS,
            max=MAX_TANK_CAPACITY_HOURS,
            step=STEP_TANK_CAPACITY_HOURS,
            unit_of_measurement="h",
            mode=selector.NumberSelectorMode.BOX,
        )
    )
    fields[
        vol.Required(
            CONF_LOW_WATER_THRESHOLD,
            default=defaults.get(CONF_LOW_WATER_THRESHOLD, DEFAULT_LOW_WATER_THRESHOLD),
        )
    ] = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=1.0,
            max=50.0,
            step=1.0,
            unit_of_measurement="%",
            mode=selector.NumberSelectorMode.BOX,
        )
    )

    for preset_key in PRESET_MODES.values():
        fields[vol.Optional(preset_key)] = dp_box

    return fields


class DewPointHygrostatConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Dew Point Hygrostat."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Handle the initial setup form."""
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_bounds(user_input)
            if not errors and user_input[CONF_TARGET_SENSOR] == user_input[CONF_HUMIDIFIER]:
                errors["base"] = "same_entity"

            if not errors:
                unique_id = f"{user_input[CONF_TARGET_SENSOR]}__{user_input[CONF_HUMIDIFIER]}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()

                data = {
                    CONF_NAME: user_input[CONF_NAME],
                    CONF_DEVICE_CLASS: user_input[CONF_DEVICE_CLASS],
                    CONF_TARGET_SENSOR: user_input[CONF_TARGET_SENSOR],
                    CONF_HUMIDIFIER: user_input[CONF_HUMIDIFIER],
                }
                options: dict[str, Any] = {
                    k: v for k, v in user_input.items() if k not in data and v is not None
                }
                return self.async_create_entry(
                    title=str(user_input[CONF_NAME]),
                    data=data,
                    options=options,
                )

        schema_dict: dict[Any, Any] = {
            vol.Required(CONF_NAME, default=DEFAULT_NAME): selector.TextSelector(),
            vol.Required(CONF_DEVICE_CLASS, default=DEFAULT_DEVICE_CLASS): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=["humidifier", "dehumidifier"],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                    translation_key="device_class",
                )
            ),
            vol.Required(CONF_TARGET_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            ),
            vol.Required(CONF_HUMIDIFIER): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=["switch", "fan", "input_boolean"])
            ),
        }
        schema_dict.update(_build_tuning_fields(user_input or {}, include_target=True))
        schema = self.add_suggested_values_to_schema(vol.Schema(schema_dict), user_input or {})
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> DewPointHygrostatOptionsFlow:
        """Create the options flow."""
        return DewPointHygrostatOptionsFlow()


class DewPointHygrostatOptionsFlow(OptionsFlow):
    """Handle options updates for Dew Point Hygrostat."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Manage tunable options."""
        errors: dict[str, str] = {}
        current = {**self.config_entry.data, **self.config_entry.options}
        controller = getattr(self.config_entry, "runtime_data", None)
        if controller is not None and getattr(controller, "tank_capacity_hours", None) is not None:
            current[CONF_TANK_CAPACITY_HOURS] = controller.tank_capacity_hours
        if CONF_ENABLE_TANK_TRACKING not in current:
            current[CONF_ENABLE_TANK_TRACKING] = (
                current.get(CONF_DEVICE_CLASS, DEFAULT_DEVICE_CLASS) == "humidifier"
            )

        if user_input is not None:
            errors = _validate_bounds(user_input)
            if not errors:
                cleaned = dict(self.config_entry.options)
                for key, val in user_input.items():
                    cleaned[key] = val
                for opt_key in _OPTIONAL_CLEARABLE:
                    if opt_key not in user_input or user_input.get(opt_key) in (None, ""):
                        cleaned.pop(opt_key, None)
                return self.async_create_entry(title="", data=cleaned)

        schema_dict = _build_tuning_fields(current, include_target=False)
        schema = self.add_suggested_values_to_schema(vol.Schema(schema_dict), user_input or current)
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
