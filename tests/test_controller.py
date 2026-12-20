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
        NUMBER = "number"
        SENSOR = "sensor"

    class UnitOfTemperature:
        CELSIUS = "°C"
        FAHRENHEIT = "°F"

    const.Platform = Platform
    const.UnitOfTemperature = UnitOfTemperature
    const.ATTR_ENTITY_ID = "entity_id"
    const.CONF_NAME = "name"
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

    pkg = types.ModuleType("custom_components")
    pkg.__path__ = [str(ROOT / "custom_components")]
    sub = types.ModuleType("custom_components.dew_point_hygrostat")
    sub.__path__ = [str(COMP_DIR)]

    for name, mod in {
        "homeassistant": ha,
        "homeassistant.const": const,
        "homeassistant.core": core,
        "homeassistant.helpers": helpers,
        "homeassistant.helpers.device_registry": dr,
        "homeassistant.helpers.event": ev,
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
                "sleep_dew_point": 11.0,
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

        # Presets save/restore target dew point
        asyncio.run(ctrl.async_set_mode("sleep"))
        self.assertEqual(ctrl.mode, "sleep")
        self.assertEqual(ctrl.target_dew_point, 11.0)
        self.assertEqual(ctrl.saved_target_dew_point, 12.0)

        asyncio.run(ctrl.async_set_mode("normal"))
        self.assertEqual(ctrl.mode, "normal")
        self.assertEqual(ctrl.target_dew_point, 12.0)
        self.assertIsNone(ctrl.saved_target_dew_point)

        # Manual turn_off forces switch off immediately
        asyncio.run(ctrl.async_turn_off())
        self.assertEqual(hass.services.calls[-1][1], "turn_off")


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


if __name__ == "__main__":
    unittest.main()
