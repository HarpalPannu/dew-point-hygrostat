"""Unit tests for Dew Point Hygrostat integration."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMP_DIR = ROOT / "custom_components" / "dew_point_hygrostat"


def _install_ha_stubs() -> None:
    """Install minimal Home Assistant stubs so controller imports cleanly without HA Core."""
    if "homeassistant" in sys.modules:
        return

    ha = types.ModuleType("homeassistant")
    const = types.ModuleType("homeassistant.const")
    core = types.ModuleType("homeassistant.core")
    helpers = types.ModuleType("homeassistant.helpers")
    dr = types.ModuleType("homeassistant.helpers.device_registry")
    ev = types.ModuleType("homeassistant.helpers.event")
    util = types.ModuleType("homeassistant.util")
    dt_mod = types.ModuleType("homeassistant.util.dt")

    class Platform:
        HUMIDIFIER = "humidifier"
        CLIMATE = "climate"
        NUMBER = "number"
        SENSOR = "sensor"
        BUTTON = "button"
        BINARY_SENSOR = "binary_sensor"

    class UnitOfTemperature:
        CELSIUS = "°C"
        FAHRENHEIT = "°F"

    class _InMemoryStore:
        _buckets: dict[str, dict] = {}

        def __init__(self, _hass, _version, key):
            self.key = key

        async def async_load(self):
            return self._buckets.get(self.key)

        async def async_save(self, data):
            self._buckets[self.key] = dict(data)

    const.Platform = Platform
    const.UnitOfTemperature = UnitOfTemperature
    const.ATTR_ENTITY_ID = "entity_id"
    const.ATTR_TEMPERATURE = "temperature"
    const.CONF_NAME = "name"
    const.PRECISION_TENTHS = 0.1
    const.SERVICE_TURN_ON = "turn_on"
    const.SERVICE_TURN_OFF = "turn_off"
    const.STATE_ON = "on"
    const.STATE_OFF = "off"
    const.STATE_UNAVAILABLE = "unavailable"
    const.STATE_UNKNOWN = "unknown"

    core.CALLBACK_TYPE = object
    core.Event = object
    core.HomeAssistant = object
    core.State = object
    core.callback = lambda fn: fn

    class DeviceInfo(dict):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)

    dr.DeviceInfo = DeviceInfo
    ev.async_call_later = lambda hass, delay, cb: (lambda: None)
    ev.async_track_state_change_event = lambda hass, ids, cb: (lambda: None)
    ev.async_track_time_interval = lambda hass, cb, iv: (lambda: None)
    dt_mod.utcnow = lambda: datetime.now(timezone.utc)
    dt_mod.DEFAULT_TIME_ZONE = timezone.utc
    dt_mod.parse_datetime = lambda s: datetime.fromisoformat(s) if s else None
    dt_mod.as_utc = lambda d: d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
    storage = types.ModuleType("homeassistant.helpers.storage")
    storage.Store = _InMemoryStore
    ep = types.ModuleType("homeassistant.helpers.entity_platform")
    ep.AddEntitiesCallback = object
    rs = types.ModuleType("homeassistant.helpers.restore_state")

    class RestoreEntity:
        pass

    rs.RestoreEntity = RestoreEntity
    comp_pkg = types.ModuleType("homeassistant.components")
    climate_mod = types.ModuleType("homeassistant.components.climate")

    class ClimateEntity:
        pass

    class ClimateEntityFeature:
        TARGET_TEMPERATURE = 1
        PRESET_MODE = 16
        TURN_OFF = 128
        TURN_ON = 256

    class HVACAction:
        OFF = "off"
        IDLE = "idle"
        DRYING = "drying"

    class HVACMode:
        OFF = "off"
        AUTO = "auto"
        DRY = "dry"

    climate_mod.ClimateEntity = ClimateEntity
    climate_mod.ClimateEntityFeature = ClimateEntityFeature
    climate_mod.HVACAction = HVACAction
    climate_mod.HVACMode = HVACMode

    pkg = types.ModuleType("custom_components")
    pkg.__path__ = [str(ROOT / "custom_components")]
    sub = types.ModuleType("custom_components.dew_point_hygrostat")
    sub.__path__ = [str(COMP_DIR)]
    sub.DewPointHygrostatConfigEntry = object

    for name, mod in {
        "homeassistant": ha,
        "homeassistant.const": const,
        "homeassistant.core": core,
        "homeassistant.components": comp_pkg,
        "homeassistant.components.climate": climate_mod,
        "homeassistant.helpers": helpers,
        "homeassistant.helpers.device_registry": dr,
        "homeassistant.helpers.entity_platform": ep,
        "homeassistant.helpers.event": ev,
        "homeassistant.helpers.restore_state": rs,
        "homeassistant.helpers.storage": storage,
        "homeassistant.util": util,
        "homeassistant.util.dt": dt_mod,
        "custom_components": pkg,
        "custom_components.dew_point_hygrostat": sub,
    }.items():
        sys.modules[name] = mod


_install_ha_stubs()

from custom_components.dew_point_hygrostat.controller import (  # noqa: E402
    DewPointController,
    evaluate_hygrostat_action,
    from_celsius,
    magnus_dew_point_from_rh,
    magnus_rh_from_dew_point,
    parse_duration,
    to_celsius,
)


class _DummyStates:
    def __init__(self, data=None):
        self._data = data or {}

    def get(self, entity_id):
        return self._data.get(entity_id)


class _DummyServices:
    def __init__(self, states):
        self.states = states
        self.calls = []

    async def async_call(self, domain, service, data, blocking=False):
        self.calls.append((domain, service, data, blocking))
        eid = data.get("entity_id")
        if eid in self.states._data and service in ("turn_on", "turn_off"):
            self.states._data[eid] = _FakeState("on" if service == "turn_on" else "off")


class _DummyHass:
    def __init__(self, states=None):
        self.states = _DummyStates(states)
        self.services = _DummyServices(self.states)


class _FakeState:
    def __init__(self, state, attributes=None, last_changed=None):
        self.state = state
        self.attributes = attributes or {}
        self.last_changed = last_changed or datetime.now(timezone.utc)


class _FakeEntry:
    def __init__(self, data, options=None, entry_id="entry1", title="Bedroom Dew"):
        self.data = data
        self.options = options or {}
        self.entry_id = entry_id
        self.title = title


class TestDewPointMath(unittest.TestCase):
    def test_magnus_round_trip(self):
        dp_in = 12.2
        temp = 23.0
        rh = magnus_rh_from_dew_point(dp_in, temp)
        self.assertGreater(rh, 48.0)
        self.assertLess(rh, 53.0)
        dp_out = magnus_dew_point_from_rh(rh, temp)
        self.assertAlmostEqual(dp_out, dp_in, places=3)

    def test_fahrenheit_conversions(self):
        self.assertAlmostEqual(to_celsius(68.0, "°F"), 20.0, places=4)
        self.assertAlmostEqual(from_celsius(20.0, "°F"), 68.0, places=4)
        self.assertAlmostEqual(to_celsius(12.5, "°C"), 12.5, places=4)

    def test_parse_duration(self):
        self.assertEqual(parse_duration({"minutes": 2, "seconds": 30}), timedelta(seconds=150))
        self.assertEqual(parse_duration(90), timedelta(seconds=90))
        self.assertIsNone(parse_duration({"minutes": 0, "seconds": 0}))
        self.assertIsNone(parse_duration(None))


class TestHysteresisEvaluation(unittest.TestCase):
    def test_humidifier_hysteresis_and_deadband(self):
        # Off -> stays off when switch is off; turns switch off if switch is on
        self.assertIsNone(evaluate_hygrostat_action(False, "humidifier", 10.0, 12.0, 0.5, 0.5, False))
        self.assertEqual(evaluate_hygrostat_action(False, "humidifier", 10.0, 12.0, 0.5, 0.5, True), "turn_off")

        # Unknown / None sensor never turns on
        self.assertIsNone(evaluate_hygrostat_action(True, "humidifier", None, 12.0, 0.5, 0.5, False))

        # Dry boundary: 12.0 - 11.5 = 0.5 -> turn on
        self.assertEqual(evaluate_hygrostat_action(True, "humidifier", 11.5, 12.0, 0.5, 0.5, False), "turn_on")
        # Deadband while off
        self.assertIsNone(evaluate_hygrostat_action(True, "humidifier", 11.6, 12.0, 0.5, 0.5, False))
        # Deadband while on -> holds on until target + wet_tol
        self.assertIsNone(evaluate_hygrostat_action(True, "humidifier", 12.4, 12.0, 0.5, 0.5, True))
        # Wet boundary: 12.5 - 12.0 = 0.5 -> turn off
        self.assertEqual(evaluate_hygrostat_action(True, "humidifier", 12.5, 12.0, 0.5, 0.5, True), "turn_off")

    def test_dehumidifier_hysteresis(self):
        self.assertEqual(evaluate_hygrostat_action(True, "dehumidifier", 16.5, 16.0, 0.5, 0.5, False), "turn_on")
        self.assertIsNone(evaluate_hygrostat_action(True, "dehumidifier", 15.8, 16.0, 0.5, 0.5, True))
        self.assertEqual(evaluate_hygrostat_action(True, "dehumidifier", 15.5, 16.0, 0.5, 0.5, True), "turn_off")


class TestControllerLifecycle(unittest.TestCase):
    def test_controller_cycle_protection_and_presets(self):
        now = datetime.now(timezone.utc)
        states = {
            "sensor.air_s3_dew_point": _FakeState("11.0", {"unit_of_measurement": "°C"}),
            "switch.humidifier_plug": _FakeState("off", last_changed=now - timedelta(seconds=20)),
        }
        hass = _DummyHass(states)
        entry = _FakeEntry(
            data={
                "name": "Dew Point Humidifier",
                "device_class": "humidifier",
                "target_sensor": "sensor.air_s3_dew_point",
                "humidifier": "switch.humidifier_plug",
            },
            options={
                "target_dew_point": 12.0,
                "min_dew_point": 4.0,
                "max_dew_point": 22.0,
                "dew_point_step": 0.5,
                "dry_tolerance": 0.5,
                "wet_tolerance": 0.5,
                "min_cycle_duration": {"minutes": 2, "seconds": 30},
                "away_dew_point": 11.0,
            },
        )
        ctrl = DewPointController(hass, entry)
        asyncio.run(ctrl.async_start())
        # Blocked by 2m30s min_cycle_duration because plug changed only 20s ago
        self.assertEqual(len(hass.services.calls), 0)

        # Manual turn_on uses force=True -> bypasses min_cycle_duration immediately
        asyncio.run(ctrl.async_turn_on())
        self.assertEqual(len(hass.services.calls), 1)
        self.assertEqual(hass.services.calls[0][1], "turn_on")

        # Presets save/restore target dew point (only away preset supported)
        asyncio.run(ctrl.async_set_mode("away"))
        self.assertEqual(ctrl.mode, "away")
        self.assertEqual(ctrl.target_dew_point, 11.0)
        self.assertEqual(ctrl.saved_target_dew_point, 12.0)

        asyncio.run(ctrl.async_set_mode("normal"))
        self.assertEqual(ctrl.mode, "normal")
        self.assertEqual(ctrl.target_dew_point, 12.0)
        self.assertIsNone(ctrl.saved_target_dew_point)

        # Manual turn_off forces switch off immediately
        asyncio.run(ctrl.async_turn_off())
        self.assertEqual(hass.services.calls[-1][1], "turn_off")


class TestWaterTankTracking(unittest.TestCase):
    def test_tank_runtime_reset_capacity_and_persistence(self):
        now = datetime.now(timezone.utc)
        states = {
            "sensor.air_s3_dew_point": _FakeState("12.0", {"unit_of_measurement": "°C"}),
            "switch.humidifier_plug": _FakeState("off", last_changed=now - timedelta(minutes=10)),
        }
        hass = _DummyHass(states)
        entry = _FakeEntry(
            entry_id="tank_test_entry",
            data={
                "name": "Dew Point Humidifier",
                "device_class": "humidifier",
                "target_sensor": "sensor.air_s3_dew_point",
                "humidifier": "switch.humidifier_plug",
            },
            options={
                "target_dew_point": 12.0,
                "min_dew_point": 4.0,
                "max_dew_point": 22.0,
                "dew_point_step": 0.5,
                "dry_tolerance": 0.5,
                "wet_tolerance": 0.5,
                "tank_capacity_hours": 10.0,
                "low_water_threshold": 15.0,
            },
        )
        ctrl = DewPointController(hass, entry)
        asyncio.run(ctrl.async_start())
        self.assertTrue(ctrl.tank_tracking_enabled)
        self.assertIsNotNone(ctrl.last_refill)
        self.assertEqual(ctrl.water_level_pct, 100)
        self.assertEqual(ctrl.water_hours_left, 10.0)
        self.assertFalse(ctrl.is_low_water)

        # Simulate ON -> 8.5 hours run -> OFF transition via _sync_tank_switch_state
        t0 = datetime(2026, 12, 19, 10, 0, 0, tzinfo=timezone.utc)
        ctrl._sync_tank_switch_state(True, t0)
        self.assertTrue(ctrl._tank_switch_is_on)
        changed = ctrl._sync_tank_switch_state(False, t0 + timedelta(hours=8, minutes=30))
        self.assertTrue(changed)
        self.assertFalse(ctrl._tank_switch_is_on)
        self.assertAlmostEqual(ctrl.tank_runtime_hours, 8.5, places=2)
        self.assertAlmostEqual(ctrl.water_hours_left, 1.5, places=1)
        self.assertEqual(ctrl.water_level_pct, 15)
        self.assertTrue(ctrl.is_low_water)

        # Capacity update immediately recalculates % & hours left and persists
        asyncio.run(ctrl.async_set_tank_capacity(20.0))
        self.assertAlmostEqual(ctrl.water_hours_left, 11.5, places=1)
        self.assertEqual(ctrl.water_level_pct, 57)
        self.assertFalse(ctrl.is_low_water)

        # Migration API: set exact runtime, refill timestamp, and capacity
        asyncio.run(
            ctrl.async_set_tank_state(
                runtime_hours=2.5,
                last_refill="2026-12-19T12:08:41-05:00",
                capacity_hours=11.5,
            )
        )
        self.assertAlmostEqual(ctrl.tank_runtime_hours, 2.5, places=2)
        self.assertAlmostEqual(ctrl.water_hours_left, 9.0, places=1)
        self.assertEqual(ctrl.water_level_pct, 78)
        self.assertEqual(ctrl.last_refill.utctimetuple()[:5], (2026, 12, 19, 17, 8))

        # Fresh controller loads persisted telemetry from Store
        ctrl2 = DewPointController(hass, entry)
        asyncio.run(ctrl2.async_load_storage())
        self.assertAlmostEqual(ctrl2.tank_runtime_hours, 2.5, places=2)
        self.assertEqual(ctrl2.tank_capacity_hours, 11.5)
        self.assertEqual(ctrl2.last_refill, ctrl.last_refill)

        # Reset button clears runtime while keeping capacity & updating refill timestamp
        ctrl2._sync_tank_switch_state(True, t0)
        asyncio.run(ctrl2.async_reset_water_tank())
        self.assertAlmostEqual(ctrl2.tank_runtime_hours, 0.0, places=2)
        self.assertEqual(ctrl2.water_level_pct, 100)
        self.assertIsNotNone(ctrl2._tank_run_started_at)


class TestMetadataJson(unittest.TestCase):
    def test_json_files_valid(self):
        for rel in (
            ROOT / "hacs.json",
            COMP_DIR / "manifest.json",
            COMP_DIR / "strings.json",
            COMP_DIR / "translations" / "en.json",
        ):
            with self.subTest(file=str(rel)):
                json.loads(rel.read_text(encoding="utf-8"))

        from custom_components.dew_point_hygrostat.const import PRESET_MODES

        manifest = json.loads((COMP_DIR / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["integration_type"], "device")
        self.assertEqual(manifest["version"], "3.3.0")
        self.assertEqual(list(PRESET_MODES.keys()), ["away"])
        for icon_name in ("icon.png", "icon@2x.png", "dark_icon.png", "dark_icon@2x.png"):
            self.assertTrue((COMP_DIR / "brand" / icon_name).is_file())


class TestClimateDialEntity(unittest.TestCase):
    def test_climate_dial_exposes_dew_point_in_celsius(self):
        from custom_components.dew_point_hygrostat.climate import DewPointClimateEntity

        states = {
            "sensor.air_s3_dew_point": _FakeState("11.24", {"unit_of_measurement": "°C"}),
            "sensor.air_s3_humidity": _FakeState("45.6", {"unit_of_measurement": "%"}),
            "switch.humidifier_plug": _FakeState("off"),
        }
        hass = _DummyHass(states)
        entry = _FakeEntry(
            entry_id="climate_test_entry",
            data={
                "name": "Dew Point Humidifier",
                "device_class": "humidifier",
                "target_sensor": "sensor.air_s3_dew_point",
                "humidifier": "switch.humidifier_plug",
            },
            options={
                "target_dew_point": 11.5,
                "min_dew_point": 4.0,
                "max_dew_point": 22.0,
                "dew_point_step": 0.5,
                "humidity_sensor": "sensor.air_s3_humidity",
            },
        )
        ctrl = DewPointController(hass, entry)
        asyncio.run(ctrl.async_start())
        ent = DewPointClimateEntity(ctrl, entry.entry_id)

        self.assertEqual(ent.native_temperature_unit, "°C")
        self.assertEqual(ent.min_temp, 4.0)
        self.assertEqual(ent.max_temp, 22.0)
        self.assertEqual(ent.target_temperature_step, 0.5)
        self.assertEqual(ent.native_current_temperature, 11.2)
        self.assertEqual(ent.native_target_temperature, 11.5)
        self.assertEqual(ent.current_humidity, 46)
        self.assertEqual(ent.hvac_mode, "auto")
        self.assertEqual(ent.hvac_action, "idle")
        self.assertEqual(ent.extra_state_attributes["humidifier_state"], "Idle")

        ctrl._switch_is_on = True
        self.assertEqual(ent.extra_state_attributes["humidifier_state"], "Misting")
        ctrl._switch_is_on = False

        asyncio.run(ent.async_set_temperature(temperature=12.5))
        self.assertEqual(ctrl.target_dew_point, 12.5)
        asyncio.run(ent.async_set_hvac_mode("off"))
        self.assertFalse(ctrl.is_on)
        self.assertEqual(ent.hvac_mode, "off")
        self.assertEqual(ent.hvac_action, "off")
        self.assertEqual(ent.extra_state_attributes["humidifier_state"], "Off")

    def test_target_humidity_from_dew_point_and_temperature(self):
        states = {
            "sensor.air_s3_dew_point": _FakeState("10.8", {"unit_of_measurement": "°C"}),
            "sensor.air_s3_temperature": _FakeState("24.0", {"unit_of_measurement": "°C"}),
            "switch.humidifier_plug": _FakeState("off"),
        }
        hass = _DummyHass(states)
        entry = _FakeEntry(
            entry_id="target_rh_test",
            data={
                "name": "Dew Point Humidifier",
                "device_class": "humidifier",
                "target_sensor": "sensor.air_s3_dew_point",
                "humidifier": "switch.humidifier_plug",
            },
            options={
                "target_dew_point": 11.0,
                "min_dew_point": 4.0,
                "max_dew_point": 22.0,
                "dew_point_step": 0.5,
                "temperature_sensor": "sensor.air_s3_temperature",
            },
        )
        ctrl = DewPointController(hass, entry)
        asyncio.run(ctrl.async_start())
        # At 24.0°C, 11.0°C dew point corresponds to ~44.0% RH
        self.assertIsNotNone(ctrl.target_humidity_pct)
        self.assertGreater(ctrl.target_humidity_pct, 43.0)
        self.assertLess(ctrl.target_humidity_pct, 45.5)

        # Cooler room (20.0°C) raises equivalent target RH% for same 11.0°C dew point
        states["sensor.air_s3_temperature"] = _FakeState("20.0", {"unit_of_measurement": "°C"})
        ctrl._sync_from_states()
        self.assertGreater(ctrl.target_humidity_pct, 55.0)
        self.assertLess(ctrl.target_humidity_pct, 58.0)


if __name__ == "__main__":
    unittest.main()
