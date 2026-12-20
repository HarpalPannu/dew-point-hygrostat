"""Core dew-point calculation and controller logic for Dew Point Hygrostat."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
import logging
import math
from typing import TYPE_CHECKING, Any

from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_NAME,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, State, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

try:
    from homeassistant.helpers.storage import Store
except ImportError:  # pragma: no cover - fallback for minimal test stubs
    Store = None  # type: ignore[assignment]

from .const import (
    ATTR_SAVED_TARGET_DEW_POINT,
    ATTR_TARGET_DEW_POINT,
    CONF_DEVICE_CLASS,
    CONF_DEW_POINT_STEP,
    CONF_DRY_TOLERANCE,
    CONF_ENABLE_TANK_TRACKING,
    CONF_HUMIDIFIER,
    CONF_HUMIDITY_SENSOR,
    CONF_INITIAL_STATE,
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
    DEFAULT_INITIAL_STATE,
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

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

_LOGGER = logging.getLogger(__name__)

_MAGNUS_A = 17.625
_MAGNUS_B = 243.04
_FLOAT_EPS = 1e-9


def clamp(val: float, lo: float, hi: float) -> float:
    """Clamp numeric value into [lo, hi]."""
    return min(hi, max(lo, val))


def to_celsius(val: float, unit: str | None) -> float:
    """Convert Fahrenheit to Celsius when unit indicates °F."""
    if unit and "f" in unit.lower():
        return (val - 32.0) * 5.0 / 9.0
    return val


def from_celsius(val_c: float, unit: str | None) -> float:
    """Convert Celsius to Fahrenheit when target unit indicates °F."""
    if unit and "f" in unit.lower():
        return (val_c * 9.0 / 5.0) + 32.0
    return val_c


def magnus_rh_from_dew_point(dew_point_c: float, temp_c: float) -> float:
    """Calculate relative humidity (%) from dew point (°C) and air temperature (°C)."""
    denom_dp = _MAGNUS_B + dew_point_c
    denom_t = _MAGNUS_B + temp_c
    if abs(denom_dp) < _FLOAT_EPS or abs(denom_t) < _FLOAT_EPS:
        return 50.0
    gamma_dp = (_MAGNUS_A * dew_point_c) / denom_dp
    gamma_t = (_MAGNUS_A * temp_c) / denom_t
    rh = 100.0 * math.exp(gamma_dp - gamma_t)
    return clamp(rh, 0.0, 100.0)


def magnus_dew_point_from_rh(rh_pct: float, temp_c: float) -> float:
    """Calculate dew point (°C) from relative humidity (%) and air temperature (°C)."""
    rh = clamp(rh_pct, 1.0, 100.0)
    denom_t = _MAGNUS_B + temp_c
    gamma_t = (_MAGNUS_A * temp_c) / (denom_t if abs(denom_t) > _FLOAT_EPS else _FLOAT_EPS)
    gamma = math.log(rh / 100.0) + gamma_t
    denom = _MAGNUS_A - gamma
    if abs(denom) < _FLOAT_EPS:
        return temp_c
    return (_MAGNUS_B * gamma) / denom


def parse_duration(value: Any) -> timedelta | None:
    """Parse timedelta, seconds, or HA DurationSelector dict to positive timedelta."""
    if value is None:
        return None
    if isinstance(value, timedelta):
        return value if value.total_seconds() > 0 else None
    if isinstance(value, (int, float)):
        return timedelta(seconds=float(value)) if value > 0 else None
    if isinstance(value, dict):
        td = timedelta(
            days=float(value.get("days", 0) or 0),
            hours=float(value.get("hours", 0) or 0),
            minutes=float(value.get("minutes", 0) or 0),
            seconds=float(value.get("seconds", 0) or 0),
            milliseconds=float(value.get("milliseconds", 0) or 0),
        )
        return td if td.total_seconds() > 0 else None
    return None


def parse_float(state_obj: State | None) -> float | None:
    """Parse a finite float from an HA State object."""
    if state_obj is None or state_obj.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, None, ""):
        return None
    try:
        val = float(state_obj.state)
    except (TypeError, ValueError):
        return None
    return val if math.isfinite(val) else None


def parse_utc_datetime(value: datetime | str | None) -> datetime | None:
    """Parse a datetime or ISO string into a UTC-aware datetime."""
    if value is None or value == "":
        return None
    dt: datetime | None = None
    if isinstance(value, datetime):
        dt = value
    else:
        raw = str(value).strip()
        parse_fn = getattr(dt_util, "parse_datetime", None)
        if callable(parse_fn):
            dt = parse_fn(raw)
        if dt is None:
            try:
                dt = datetime.fromisoformat(raw.replace(" ", "T") if " " in raw and "T" not in raw else raw)
            except ValueError:
                return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        local_tz = getattr(dt_util, "DEFAULT_TIME_ZONE", None) or datetime.now().astimezone().tzinfo
        dt = dt.replace(tzinfo=local_tz)
    as_utc_fn = getattr(dt_util, "as_utc", None)
    if callable(as_utc_fn):
        return as_utc_fn(dt)
    return dt.astimezone(timezone.utc)


def evaluate_hygrostat_action(
    is_on: bool,
    device_class: str,
    current_dp: float | None,
    target_dp: float,
    dry_tol: float,
    wet_tol: float,
    switch_is_on: bool,
) -> str | None:
    """Return 'turn_on', 'turn_off', or None (hold within deadband)."""
    if not is_on:
        return "turn_off" if switch_is_on else None
    if current_dp is None or not math.isfinite(current_dp):
        return None

    too_dry = (target_dp - current_dp) >= (dry_tol - _FLOAT_EPS)
    too_wet = (current_dp - target_dp) >= (wet_tol - _FLOAT_EPS)

    if device_class == "dehumidifier":
        if not switch_is_on and too_wet:
            return "turn_on"
        if switch_is_on and too_dry:
            return "turn_off"
        return None

    if not switch_is_on and too_dry:
        return "turn_on"
    if switch_is_on and too_wet:
        return "turn_off"
    return None


class DewPointController:
    """Manages dew point telemetry, hysteresis evaluation, timers, and switch control."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        cfg = {**entry.data, **entry.options}

        self.name: str = str(cfg.get(CONF_NAME) or entry.title or DEFAULT_NAME)
        self.device_class_str: str = str(cfg.get(CONF_DEVICE_CLASS) or DEFAULT_DEVICE_CLASS)
        self.target_sensor: str = str(cfg[CONF_TARGET_SENSOR])
        self.switch_entity_id: str = str(cfg[CONF_HUMIDIFIER])
        self.humidity_sensor: str | None = cfg.get(CONF_HUMIDITY_SENSOR) or None
        self.temperature_sensor: str | None = cfg.get(CONF_TEMPERATURE_SENSOR) or None

        self.min_dew_point: float = float(cfg.get(CONF_MIN_DEW_POINT, DEFAULT_MIN_DEW_POINT))
        raw_max = float(cfg.get(CONF_MAX_DEW_POINT, DEFAULT_MAX_DEW_POINT))
        self.max_dew_point: float = raw_max if raw_max > self.min_dew_point else self.min_dew_point + 10.0
        self.dew_point_step: float = max(0.1, float(cfg.get(CONF_DEW_POINT_STEP, DEFAULT_DEW_POINT_STEP)))
        self.dry_tolerance: float = max(0.0, float(cfg.get(CONF_DRY_TOLERANCE, DEFAULT_DRY_TOLERANCE)))
        self.wet_tolerance: float = max(0.0, float(cfg.get(CONF_WET_TOLERANCE, DEFAULT_WET_TOLERANCE)))

        self.min_cycle_duration: timedelta | None = parse_duration(cfg.get(CONF_MIN_CYCLE_DURATION))
        self.keep_alive: timedelta | None = parse_duration(cfg.get(CONF_KEEP_ALIVE))
        self.sensor_stale_duration: timedelta | None = parse_duration(cfg.get(CONF_SENSOR_STALE_DURATION))

        raw_tank_enabled = cfg.get(CONF_ENABLE_TANK_TRACKING)
        self.tank_tracking_enabled: bool = (
            bool(raw_tank_enabled)
            if raw_tank_enabled is not None
            else self.device_class_str == "humidifier"
        )
        cap_raw = cfg.get(CONF_TANK_CAPACITY_HOURS, DEFAULT_TANK_CAPACITY_HOURS)
        self._configured_tank_capacity: float = round(
            clamp(float(cap_raw), MIN_TANK_CAPACITY_HOURS, MAX_TANK_CAPACITY_HOURS) / STEP_TANK_CAPACITY_HOURS
        ) * STEP_TANK_CAPACITY_HOURS
        self.tank_capacity_hours: float = self._configured_tank_capacity
        self.low_water_threshold: float = round(
            clamp(float(cfg.get(CONF_LOW_WATER_THRESHOLD, DEFAULT_LOW_WATER_THRESHOLD)), 1.0, 50.0),
            1,
        )

        self.presets: dict[str, float] = {}
        for mode_name, conf_key in PRESET_MODES.items():
            raw_p = cfg.get(conf_key)
            if raw_p is not None and raw_p != "":
                try:
                    self.presets[mode_name] = clamp(float(raw_p), self.min_dew_point, self.max_dew_point)
                except (TypeError, ValueError):
                    pass

        default_target = clamp(
            float(cfg.get(CONF_TARGET_DEW_POINT, DEFAULT_TARGET_DEW_POINT)),
            self.min_dew_point,
            self.max_dew_point,
        )
        self.is_on: bool = bool(cfg.get(CONF_INITIAL_STATE, DEFAULT_INITIAL_STATE))
        self.target_dew_point: float = default_target
        self.saved_target_dew_point: float | None = None
        self.mode: str | None = "normal" if self.presets else None

        self.current_dew_point: float | None = None
        self.current_humidity: float | None = None
        self.current_temperature: float | None = None
        self.temperature_unit: str | None = None
        self.dew_point_unit: str = UnitOfTemperature.CELSIUS

        self.humidifier_entity_id: str | None = None
        self.climate_entity_id: str | None = None
        self.target_number_entity_id: str | None = None
        self.target_humidity_entity_id: str | None = None
        self.water_level_entity_id: str | None = None
        self.water_hours_left_entity_id: str | None = None
        self.tank_runtime_entity_id: str | None = None
        self.tank_capacity_entity_id: str | None = None
        self.last_refill_entity_id: str | None = None
        self.reset_tank_button_entity_id: str | None = None
        self.low_water_entity_id: str | None = None

        self._tank_runtime_base_seconds: float = 0.0
        self._tank_run_started_at: datetime | None = None
        self._tank_switch_is_on: bool = False
        self.last_refill: datetime | None = None
        self._storage_loaded: bool = False
        self._last_tank_save: datetime | None = None
        self._store: Any = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}") if Store is not None else None

        self._switch_is_on: bool = False
        self._last_switch_change: datetime | None = None
        self._pending_cmd_until: datetime | None = None
        self._operate_lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._unsub_track: CALLBACK_TYPE | None = None
        self._unsub_keep_alive: CALLBACK_TYPE | None = None
        self._unsub_cycle_timer: CALLBACK_TYPE | None = None
        self._unsub_stale_timer: CALLBACK_TYPE | None = None
        self._unsub_tank_ticker: CALLBACK_TYPE | None = None
        self._started: bool = False

    @property
    def device_info(self) -> DeviceInfo:
        """Shared device metadata for humidifier, target number, sensors, and tank controls."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            name=self.name,
            manufacturer="Dew Point Hygrostat",
            model="Dew Point Hygrostat & Tank Controller",
        )

    @property
    def switch_is_on(self) -> bool:
        """Return live state of controlled switch/fan entity."""
        return self._switch_is_on

    @property
    def humidifier_state(self) -> str:
        """Return clear operating state: Off, Idle, Misting, or Drying."""
        if not self.is_on:
            return "Off"
        if self._switch_is_on:
            return "Drying" if self.device_class_str == "dehumidifier" else "Misting"
        return "Idle"

    def _current_runtime_seconds(self, now: datetime | None = None) -> float:
        """Compute total elapsed tank runtime seconds without mutating run-start markers."""
        ref_now = now or dt_util.utcnow()
        active = 0.0
        if self._tank_run_started_at is not None:
            active = max(0.0, (ref_now - self._tank_run_started_at).total_seconds())
        return max(0.0, self._tank_runtime_base_seconds + active)

    @property
    def tank_runtime_hours(self) -> float:
        """Return cumulative humidifier runtime in hours since the last refill."""
        return round(self._current_runtime_seconds() / 3600.0, 2)

    @property
    def water_hours_left(self) -> float:
        """Return estimated remaining tank runtime hours."""
        return round(max(0.0, self.tank_capacity_hours - (self._current_runtime_seconds() / 3600.0)), 1)

    @property
    def water_level_pct(self) -> int:
        """Return remaining water percentage (0-100)."""
        if self.tank_capacity_hours <= 0:
            return 0
        used_hours = self._current_runtime_seconds() / 3600.0
        pct = (1.0 - (used_hours / self.tank_capacity_hours)) * 100.0
        return int(round(clamp(pct, 0.0, 100.0)))

    @property
    def is_low_water(self) -> bool:
        """Return True when remaining water percentage is at or below threshold."""
        return self.water_level_pct <= self.low_water_threshold

    @property
    def target_humidity_pct(self) -> float | None:
        """Return equivalent relative humidity (%) for target_dew_point at current air temperature."""
        if self.temperature_sensor is None or self.current_temperature is None:
            return None
        dp_c = to_celsius(self.target_dew_point, self.dew_point_unit)
        t_c = to_celsius(self.current_temperature, self.temperature_unit)
        return round(clamp(magnus_rh_from_dew_point(dp_c, t_c), 0.0, 100.0), 1)

    def _schedule_save(self) -> None:
        """Schedule storage persistence asynchronously when supported by hass."""
        if self._store is not None and hasattr(self.hass, "async_create_task"):
            self.hass.async_create_task(self.async_save_storage())

    async def async_load_storage(self) -> None:
        """Load persisted controller & water tank state from HA Store."""
        if self._store is None:
            return
        data = await self._store.async_load()
        if not isinstance(data, dict):
            return
        self._storage_loaded = True
        if isinstance(data.get("is_on"), bool):
            self.is_on = data["is_on"]
        if (tdp := data.get("target_dew_point")) is not None:
            try:
                val = float(tdp)
                if math.isfinite(val):
                    self.target_dew_point = clamp(val, self.min_dew_point, self.max_dew_point)
            except (TypeError, ValueError):
                pass
        if "saved_target_dew_point" in data:
            saved = data.get("saved_target_dew_point")
            if saved is None:
                self.saved_target_dew_point = None
            else:
                try:
                    sval = float(saved)
                    if math.isfinite(sval):
                        self.saved_target_dew_point = clamp(sval, self.min_dew_point, self.max_dew_point)
                except (TypeError, ValueError):
                    pass
        if (mode := data.get("mode")) in self.available_modes:
            self.mode = mode
        if (rt_sec := data.get("tank_runtime_seconds")) is not None:
            try:
                rval = float(rt_sec)
                if math.isfinite(rval):
                    self._tank_runtime_base_seconds = max(0.0, rval)
            except (TypeError, ValueError):
                pass
        if (refill := parse_utc_datetime(data.get("last_refill"))) is not None:
            self.last_refill = refill
        stored_opt_cap = data.get("options_tank_capacity_hours")
        if (
            stored_opt_cap is not None
            and abs(float(stored_opt_cap) - self._configured_tank_capacity) < _FLOAT_EPS
            and data.get("tank_capacity_hours") is not None
        ):
            try:
                cval = float(data["tank_capacity_hours"])
                if math.isfinite(cval):
                    self.tank_capacity_hours = (
                        round(clamp(cval, MIN_TANK_CAPACITY_HOURS, MAX_TANK_CAPACITY_HOURS) / STEP_TANK_CAPACITY_HOURS)
                        * STEP_TANK_CAPACITY_HOURS
                    )
            except (TypeError, ValueError):
                pass

    async def async_save_storage(self) -> None:
        """Persist controller & water tank state to HA Store."""
        if self._store is None:
            return
        now = dt_util.utcnow()
        payload = {
            "is_on": self.is_on,
            "target_dew_point": self.target_dew_point,
            "saved_target_dew_point": self.saved_target_dew_point,
            "mode": self.mode,
            "tank_runtime_seconds": round(self._current_runtime_seconds(now), 2),
            "last_refill": self.last_refill.isoformat() if self.last_refill is not None else None,
            "tank_capacity_hours": self.tank_capacity_hours,
            "options_tank_capacity_hours": self._configured_tank_capacity,
        }
        await self._store.async_save(payload)
        self._last_tank_save = now
        self._storage_loaded = True

    @property
    def available_modes(self) -> list[str]:
        """Return available modes when presets are configured."""
        if not self.presets:
            return []
        return ["normal", *self.presets.keys()]

    def register_listener(self, cb: Callable[[], None]) -> CALLBACK_TYPE:
        """Subscribe an entity callback to controller state changes."""
        self._listeners.append(cb)

        def _remove() -> None:
            if cb in self._listeners:
                self._listeners.remove(cb)

        return _remove

    @callback
    def notify_listeners(self) -> None:
        """Notify all subscribed entities of state changes."""
        for cb in list(self._listeners):
            cb()

    def restore_state(self, last_state: State | None) -> None:
        """Restore power state, target dew point, saved target, and preset mode."""
        if self._storage_loaded or last_state is None:
            return
        if last_state.state in (STATE_ON, "auto", "dry", "off"):
            self.is_on = last_state.state != "off"
        attrs = last_state.attributes or {}
        if (tdp := attrs.get(ATTR_TARGET_DEW_POINT)) is not None:
            try:
                val = float(tdp)
                if math.isfinite(val):
                    self.target_dew_point = clamp(val, self.min_dew_point, self.max_dew_point)
            except (TypeError, ValueError):
                pass
        if (saved := attrs.get(ATTR_SAVED_TARGET_DEW_POINT)) is not None:
            try:
                sval = float(saved)
                if math.isfinite(sval):
                    self.saved_target_dew_point = clamp(sval, self.min_dew_point, self.max_dew_point)
            except (TypeError, ValueError):
                pass
        if (mode := attrs.get("mode")) in self.available_modes:
            self.mode = mode
        self._schedule_save()

    async def async_start(self) -> None:
        """Attach state listeners, read initial states, and start control timers."""
        if self._started:
            return
        self._started = True

        tracked = [self.target_sensor, self.switch_entity_id]
        if self.humidity_sensor:
            tracked.append(self.humidity_sensor)
        if self.temperature_sensor:
            tracked.append(self.temperature_sensor)

        self._unsub_track = async_track_state_change_event(
            self.hass, tracked, self._async_tracked_state_changed
        )

        if self.keep_alive is not None:
            self._unsub_keep_alive = async_track_time_interval(
                self.hass, self._async_keep_alive_cb, self.keep_alive
            )

        self._sync_from_states()
        if self.tank_tracking_enabled and self.last_refill is None:
            self.last_refill = dt_util.utcnow()
            await self.async_save_storage()
        await self._async_operate(force=False)
        self.notify_listeners()

    async def async_cleanup(self) -> None:
        """Detach listeners, flush active tank runtime, and cancel pending timers on unload."""
        for attr in ("_unsub_track", "_unsub_keep_alive", "_unsub_cycle_timer", "_unsub_stale_timer", "_unsub_tank_ticker"):
            unsub = getattr(self, attr, None)
            if unsub is not None:
                unsub()
                setattr(self, attr, None)
        if self._tank_run_started_at is not None:
            now = dt_util.utcnow()
            self._tank_runtime_base_seconds += max(0.0, (now - self._tank_run_started_at).total_seconds())
            self._tank_run_started_at = None
        self._tank_switch_is_on = False
        await self.async_save_storage()
        self._started = False

    def _sync_tank_switch_state(self, actual_sw_on: bool, now: datetime) -> bool:
        """Track real switch ON/OFF transitions for accurate tank runtime accrual."""
        if not self.tank_tracking_enabled:
            return False
        if actual_sw_on and not self._tank_switch_is_on:
            self._tank_switch_is_on = True
            self._tank_run_started_at = now
            if self._unsub_tank_ticker is None:
                self._unsub_tank_ticker = async_track_time_interval(
                    self.hass, self._async_tank_tick_cb, timedelta(seconds=60)
                )
            return False
        if not actual_sw_on and self._tank_switch_is_on:
            if self._tank_run_started_at is not None:
                self._tank_runtime_base_seconds += max(0.0, (now - self._tank_run_started_at).total_seconds())
                self._tank_run_started_at = None
            self._tank_switch_is_on = False
            if self._unsub_tank_ticker is not None:
                self._unsub_tank_ticker()
                self._unsub_tank_ticker = None
            return True
        return False

    def _sync_from_states(self) -> None:
        """Refresh cached sensor and switch states from hass.states."""
        states = self.hass.states

        dp_state = states.get(self.target_sensor)
        dp_val = parse_float(dp_state)
        self.current_dew_point = dp_val
        if dp_state and (uom := dp_state.attributes.get("unit_of_measurement")):
            self.dew_point_unit = str(uom)
        if dp_val is not None:
            self._arm_stale_timer()

        sw_state = states.get(self.switch_entity_id)
        actual_sw_on = bool(sw_state and sw_state.state == STATE_ON)
        now = dt_util.utcnow()
        if self._sync_tank_switch_state(actual_sw_on, now):
            self._schedule_save()

        new_sw_on = actual_sw_on
        if (
            self._pending_cmd_until is not None
            and now < self._pending_cmd_until
            and new_sw_on != self._switch_is_on
        ):
            new_sw_on = self._switch_is_on
        else:
            self._pending_cmd_until = None
            if sw_state and sw_state.last_changed:
                if self._last_switch_change is None or new_sw_on != self._switch_is_on:
                    self._last_switch_change = sw_state.last_changed
        self._switch_is_on = new_sw_on
        if not new_sw_on and self._unsub_cycle_timer is not None and not self.is_on:
            self._unsub_cycle_timer()
            self._unsub_cycle_timer = None

        self.current_humidity = parse_float(states.get(self.humidity_sensor)) if self.humidity_sensor else None
        if self.temperature_sensor:
            t_state = states.get(self.temperature_sensor)
            self.current_temperature = parse_float(t_state)
            self.temperature_unit = (
                str(t_state.attributes.get("unit_of_measurement"))
                if t_state and t_state.attributes.get("unit_of_measurement")
                else self.dew_point_unit
            )
        else:
            self.current_temperature = None
            self.temperature_unit = None

    def _arm_stale_timer(self) -> None:
        """Reset sensor staleness watchdog whenever a valid reading arrives."""
        if self.sensor_stale_duration is None:
            return
        if self._unsub_stale_timer is not None:
            self._unsub_stale_timer()
            self._unsub_stale_timer = None
        self._unsub_stale_timer = async_call_later(
            self.hass,
            self.sensor_stale_duration,
            self._async_stale_timeout_cb,
        )

    async def _async_stale_timeout_cb(self, _now: datetime) -> None:
        """Turn off switch safely if target dew point sensor goes stale."""
        self._unsub_stale_timer = None
        _LOGGER.warning(
            "%s: target sensor %s stale for %s; turning off %s",
            self.name,
            self.target_sensor,
            self.sensor_stale_duration,
            self.switch_entity_id,
        )
        if self._switch_is_on:
            await self._async_call_switch(False)
            self.notify_listeners()

    async def _async_tank_tick_cb(self, _now: datetime) -> None:
        """Refresh tank sensors every minute while active and checkpoint to Store every 5 min."""
        self.notify_listeners()
        if self._last_tank_save is None or (_now - self._last_tank_save).total_seconds() >= 300:
            await self.async_save_storage()

    async def _async_cycle_timer_cb(self, _now: datetime) -> None:
        """Re-evaluate hysteresis once min_cycle_duration has elapsed."""
        self._unsub_cycle_timer = None
        await self._async_operate(force=False)
        self.notify_listeners()

    async def _async_keep_alive_cb(self, _now: datetime) -> None:
        """Re-assert expected switch state on keep_alive interval."""
        async with self._operate_lock:
            self._sync_from_states()
            action = evaluate_hygrostat_action(
                self.is_on,
                self.device_class_str,
                self.current_dew_point,
                self.target_dew_point,
                self.dry_tolerance,
                self.wet_tolerance,
                self._switch_is_on,
            )
            if action == "turn_on":
                await self._async_call_switch(True)
            elif action == "turn_off":
                await self._async_call_switch(False)
            elif self.is_on:
                await self._async_call_switch(self._switch_is_on)

    @callback
    def _async_tracked_state_changed(self, event: Event) -> None:
        """React to state updates from dew point sensor, switch, or optional sensors."""
        entity_id = event.data.get("entity_id")
        if entity_id == self.switch_entity_id:
            old_s = event.data.get("old_state")
            new_s = event.data.get("new_state")
            if new_s and new_s.state != (old_s.state if old_s else None):
                self._last_switch_change = new_s.last_changed or dt_util.utcnow()
        self.hass.async_create_task(self._async_handle_tracked_update())

    async def _async_handle_tracked_update(self) -> None:
        self._sync_from_states()
        await self._async_operate(force=False)
        self.notify_listeners()

    async def async_turn_on(self) -> None:
        """Enable the hygrostat controller and evaluate immediately."""
        self.is_on = True
        self._sync_from_states()
        await self._async_operate(force=True)
        await self.async_save_storage()
        self.notify_listeners()

    async def async_turn_off(self) -> None:
        """Disable the hygrostat controller and force the switch OFF."""
        self.is_on = False
        if self._unsub_cycle_timer is not None:
            self._unsub_cycle_timer()
            self._unsub_cycle_timer = None
        await self._async_operate(force=True)
        await self.async_save_storage()
        self.notify_listeners()

    async def async_set_target_dew_point(self, value: float, *, from_preset: bool = False) -> None:
        """Update target dew point (°C/°F) and re-evaluate control."""
        step = self.dew_point_step
        snapped = round(float(value) / step) * step if step > 0 else float(value)
        clamped = round(clamp(snapped, self.min_dew_point, self.max_dew_point), 2)
        self.target_dew_point = clamped
        if not from_preset and self.presets and self.mode != "normal":
            self.mode = "normal"
            self.saved_target_dew_point = None
        self._sync_from_states()
        await self._async_operate(force=False)
        await self.async_save_storage()
        self.notify_listeners()

    async def async_set_tank_capacity(self, hours: float) -> None:
        """Update rated water tank runtime capacity (hours) and persist."""
        snapped = round(clamp(float(hours), MIN_TANK_CAPACITY_HOURS, MAX_TANK_CAPACITY_HOURS) / STEP_TANK_CAPACITY_HOURS) * STEP_TANK_CAPACITY_HOURS
        self.tank_capacity_hours = round(snapped, 1)
        await self.async_save_storage()
        self.notify_listeners()

    async def async_reset_water_tank(self) -> None:
        """Mark tank refilled: reset runtime counter to 0 and record refill timestamp."""
        now = dt_util.utcnow()
        self._tank_runtime_base_seconds = 0.0
        self.last_refill = now
        self._tank_run_started_at = now if self._tank_switch_is_on else None
        await self.async_save_storage()
        self.notify_listeners()

    async def async_set_tank_state(
        self,
        *,
        runtime_hours: float | None = None,
        last_refill: datetime | str | None = None,
        capacity_hours: float | None = None,
    ) -> None:
        """Manually migrate or adjust tank runtime, refill timestamp, and capacity."""
        if runtime_hours is not None:
            self._tank_runtime_base_seconds = max(0.0, float(runtime_hours) * 3600.0)
            if self._tank_switch_is_on:
                self._tank_run_started_at = dt_util.utcnow()
        if last_refill is not None:
            parsed = parse_utc_datetime(last_refill)
            if parsed is None:
                raise ValueError(f"Invalid last_refill timestamp: {last_refill}")
            self.last_refill = parsed
        if capacity_hours is not None:
            snapped = round(clamp(float(capacity_hours), MIN_TANK_CAPACITY_HOURS, MAX_TANK_CAPACITY_HOURS) / STEP_TANK_CAPACITY_HOURS) * STEP_TANK_CAPACITY_HOURS
            self.tank_capacity_hours = round(snapped, 1)
        await self.async_save_storage()
        self.notify_listeners()

    async def async_set_mode(self, mode: str) -> None:
        """Activate a preset dew point mode or return to 'normal'."""
        if not self.presets or mode not in self.available_modes:
            raise ValueError(f"Unsupported mode: {mode}")
        if mode == "normal":
            self.mode = "normal"
            if self.saved_target_dew_point is not None:
                restored = self.saved_target_dew_point
                self.saved_target_dew_point = None
                await self.async_set_target_dew_point(restored, from_preset=True)
            else:
                await self.async_save_storage()
                self.notify_listeners()
            return

        if self.mode == "normal" or self.saved_target_dew_point is None:
            self.saved_target_dew_point = self.target_dew_point
        self.mode = mode
        await self.async_set_target_dew_point(self.presets[mode], from_preset=True)

    async def _async_operate(self, *, force: bool) -> None:
        """Evaluate hysteresis and toggle controlled switch honoring min_cycle_duration."""
        async with self._operate_lock:
            action = evaluate_hygrostat_action(
                self.is_on,
                self.device_class_str,
                self.current_dew_point,
                self.target_dew_point,
                self.dry_tolerance,
                self.wet_tolerance,
                self._switch_is_on,
            )
            if action is None:
                return

            if not force and self.min_cycle_duration is not None and self._last_switch_change is not None:
                elapsed = dt_util.utcnow() - self._last_switch_change
                remaining = (self.min_cycle_duration - elapsed).total_seconds()
                if remaining > 0.05:
                    if self._unsub_cycle_timer is None:
                        self._unsub_cycle_timer = async_call_later(
                            self.hass,
                            remaining,
                            self._async_cycle_timer_cb,
                        )
                    return

            if self._unsub_cycle_timer is not None:
                self._unsub_cycle_timer()
                self._unsub_cycle_timer = None

            await self._async_call_switch(action == "turn_on")

    async def _async_call_switch(self, turn_on: bool) -> None:
        """Invoke turn_on / turn_off on the controlled switch entity."""
        domain = self.switch_entity_id.split(".", 1)[0]
        service = SERVICE_TURN_ON if turn_on else SERVICE_TURN_OFF
        now = dt_util.utcnow()
        self._switch_is_on = turn_on
        self._last_switch_change = now
        self._pending_cmd_until = now + timedelta(seconds=3)
        await self.hass.services.async_call(
            domain,
            service,
            {ATTR_ENTITY_ID: self.switch_entity_id},
            blocking=False,
        )
