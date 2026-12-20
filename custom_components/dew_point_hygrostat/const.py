"""Constants for the Dew Point Hygrostat integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "dew_point_hygrostat"
PLATFORMS: list[Platform] = [
    Platform.CLIMATE,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.BUTTON,
    Platform.BINARY_SENSOR,
]

CONF_TARGET_SENSOR = "target_sensor"
CONF_HUMIDIFIER = "humidifier"
CONF_DEVICE_CLASS = "device_class"
CONF_TARGET_DEW_POINT = "target_dew_point"
CONF_MIN_DEW_POINT = "min_dew_point"
CONF_MAX_DEW_POINT = "max_dew_point"
CONF_DEW_POINT_STEP = "dew_point_step"
CONF_DRY_TOLERANCE = "dry_tolerance"
CONF_WET_TOLERANCE = "wet_tolerance"
CONF_MIN_CYCLE_DURATION = "min_cycle_duration"
CONF_KEEP_ALIVE = "keep_alive"
CONF_SENSOR_STALE_DURATION = "sensor_stale_duration"
CONF_HUMIDITY_SENSOR = "humidity_sensor"
CONF_TEMPERATURE_SENSOR = "temperature_sensor"
CONF_INITIAL_STATE = "initial_state"
CONF_ENABLE_TANK_TRACKING = "enable_tank_tracking"
CONF_TANK_CAPACITY_HOURS = "tank_capacity_hours"
CONF_LOW_WATER_THRESHOLD = "low_water_threshold"

PRESET_MODES: dict[str, str] = {
    "away": "away_dew_point",
    "comfort": "comfort_dew_point",
    "home": "home_dew_point",
    "sleep": "sleep_dew_point",
    "eco": "eco_dew_point",
    "boost": "boost_dew_point",
}

DEFAULT_NAME = "Dew Point Hygrostat"
DEFAULT_DEVICE_CLASS = "humidifier"
DEFAULT_TARGET_DEW_POINT = 12.0
DEFAULT_MIN_DEW_POINT = 4.0
DEFAULT_MAX_DEW_POINT = 22.0
DEFAULT_DEW_POINT_STEP = 0.5
DEFAULT_DRY_TOLERANCE = 0.5
DEFAULT_WET_TOLERANCE = 0.5
DEFAULT_INITIAL_STATE = True
DEFAULT_TANK_CAPACITY_HOURS = 12.0
DEFAULT_LOW_WATER_THRESHOLD = 15.0
MIN_TANK_CAPACITY_HOURS = 1.0
MAX_TANK_CAPACITY_HOURS = 72.0
STEP_TANK_CAPACITY_HOURS = 0.5

SERVICE_SET_TARGET_DEW_POINT = "set_target_dew_point"
SERVICE_RESET_WATER_TANK = "reset_water_tank"
SERVICE_SET_TANK_STATE = "set_tank_state"
ATTR_DEW_POINT = "dew_point"
ATTR_RUNTIME_HOURS = "runtime_hours"
ATTR_LAST_REFILL = "last_refill"
ATTR_CAPACITY_HOURS = "capacity_hours"

ATTR_CONTROL_MODE = "control_mode"
ATTR_CURRENT_DEW_POINT = "current_dew_point"
ATTR_TARGET_DEW_POINT = "target_dew_point"
ATTR_MIN_DEW_POINT = "min_dew_point"
ATTR_MAX_DEW_POINT = "max_dew_point"
ATTR_DEW_POINT_STEP = "dew_point_step"
ATTR_DEW_POINT_UNIT = "dew_point_unit"
ATTR_DRY_TOLERANCE = "dry_tolerance"
ATTR_WET_TOLERANCE = "wet_tolerance"
ATTR_TARGET_SENSOR = "target_sensor"
ATTR_HUMIDIFIER_SWITCH = "humidifier_switch"
ATTR_TARGET_DEW_POINT_ENTITY_ID = "target_dew_point_entity_id"
ATTR_TARGET_HUMIDITY = "target_humidity"
ATTR_TARGET_HUMIDITY_ENTITY_ID = "target_humidity_entity_id"
ATTR_CLIMATE_ENTITY_ID = "climate_entity_id"
ATTR_SAVED_TARGET_DEW_POINT = "saved_target_dew_point"

ATTR_TANK_TRACKING_ENABLED = "tank_tracking_enabled"
ATTR_WATER_LEVEL = "water_level"
ATTR_WATER_HOURS_LEFT = "water_hours_left"
ATTR_TANK_RUNTIME_HOURS = "tank_runtime_hours"
ATTR_TANK_CAPACITY_HOURS = "tank_capacity_hours"
ATTR_LOW_WATER = "low_water"
ATTR_WATER_LEVEL_ENTITY_ID = "water_level_entity_id"
ATTR_WATER_HOURS_LEFT_ENTITY_ID = "water_hours_left_entity_id"
ATTR_TANK_RUNTIME_ENTITY_ID = "tank_runtime_entity_id"
ATTR_TANK_CAPACITY_ENTITY_ID = "tank_capacity_entity_id"
ATTR_LAST_REFILL_ENTITY_ID = "last_refill_entity_id"
ATTR_RESET_TANK_BUTTON_ENTITY_ID = "reset_tank_button_entity_id"
ATTR_LOW_WATER_ENTITY_ID = "low_water_entity_id"
