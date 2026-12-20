# Dew Point Hygrostat (`dew_point_hygrostat`)

A HACS-compatible Home Assistant integration that behaves like **Generic Hygrostat** driven by a **dew point sensor** (`°C` / `°F`), with **built-in water tank level tracking** grouped cleanly under a single device on Home Assistant's **Integrations** page (`integration_type: device`).

Controlling moisture by dew point tracks absolute indoor moisture content regardless of room temperature swings — without needing extra `history_stats`, `template`, `input_number`, `input_datetime`, or `script` helpers for tank tracking.

## Features

- **Native Humidifier Entity (`humidifier.*`)**: Full Home Assistant humidifier/dehumidifier support (`on`, `off`, `humidifying`, `drying`, `idle`) with optional preset modes (`away`, `comfort`, `home`, `sleep`, `eco`, `boost`).
- **True Dew Point Setpoint Entity (`number.*`)**: Dedicated slider `number` entity calibrated in `°C` / `°F` with configurable `min`, `max`, and `step` (`0.5°C` default), plus service `dew_point_hygrostat.set_target_dew_point`.
- **Built-in Water Tank Tracking**:
  - Automatically tracks real actuator `on` runtime accurately (no phantom counting during Zigbee transition delays) and persists across Home Assistant restarts via `.storage`.
  - Exposes **Water level** (`%`), **Water hours left** (`h`), **Tank runtime** (`h`), **Last refill** (`timestamp`), configurable **Tank capacity** (`1.0–72.0 h`), **Low water** alert (`binary_sensor`), and a one-tap **Reset water tank** (`button`).
- **Dew Point Delta Sensor (`sensor.*`)**: Live signed difference (`current_dew_point - target_dew_point`).
- **Hysteresis & Compressor/Plug Protection**: Independent `dry_tolerance` and `wet_tolerance` setpoints, `min_cycle_duration` with automatic deferred retry when cooldown expires, optional `keep_alive` interval, and optional `sensor_stale_duration` failsafe cutoff.
- **Optional Temperature/RH Bridging**: Optionally link `humidity_sensor` and `temperature_sensor` so standard HA humidifier dials convert RH% ↔ Dew Point dynamically via the Magnus formula while storing exact dew point attributes for custom cards.

## Installation

### HACS / Marketplace (Custom Repository)

1. Open **HACS / Marketplace** in Home Assistant → top-right menu (`⋮`) → **Custom repositories**.
2. Add `https://github.com/HarpalPannu/dew-point-hygrostat` with category **Integration**.
3. Download **Dew Point Hygrostat** and restart Home Assistant.
4. Go to **Settings → Devices & services → + Add integration** and select **Dew Point Hygrostat**.

## Entities Created (All-in-One Device)

For an instance named **Dew Point Humidifier**:

| Entity | Platform | Description |
| :--- | :--- | :--- |
| `humidifier.dew_point_humidifier` | Humidifier | Main dew-point control entity + tank/target attributes |
| `climate.dew_point_humidifier_dew_point_dial` | Climate | Native Home Assistant `°C` / `°F` circular dial (`0.5°` step) |
| `number.dew_point_humidifier_target_dew_point` | Number | Target dew point setpoint slider (`°C` / `°F`) |
| `number.dew_point_humidifier_tank_capacity` | Number *(Config)* | Rated water tank runtime hours (`1.0–72.0 h`) |
| `sensor.dew_point_humidifier_dew_point_delta` | Sensor | Signed offset (`current_dew_point - target_dew_point`) |
| `sensor.dew_point_humidifier_water_level` | Sensor | Remaining water level (`%`) |
| `sensor.dew_point_humidifier_water_hours_left` | Sensor | Estimated hours remaining before empty (`h`) |
| `sensor.dew_point_humidifier_tank_runtime` | Sensor | Cumulative runtime hours since last refill (`h`) |
| `sensor.dew_point_humidifier_last_refill` | Sensor *(Timestamp)* | When the water tank was last refilled |
| `button.dew_point_humidifier_reset_water_tank` | Button | Marks the water tank refilled (resets runtime to `0 h`) |
| `binary_sensor.dew_point_humidifier_low_water` | Binary Sensor | Turns `on` when water level reaches threshold (default `15%`) |

## Services

### `dew_point_hygrostat.set_target_dew_point`
```yaml
action: dew_point_hygrostat.set_target_dew_point
target:
  entity_id: humidifier.dew_point_humidifier
data:
  dew_point: 12.5
```

### `dew_point_hygrostat.reset_water_tank`
```yaml
action: dew_point_hygrostat.reset_water_tank
target:
  entity_id: humidifier.dew_point_humidifier
```

### `dew_point_hygrostat.set_tank_state`
```yaml
action: dew_point_hygrostat.set_tank_state
target:
  entity_id: humidifier.dew_point_humidifier
data:
  runtime_hours: 2.4
  last_refill: "2026-12-19T12:08:41-05:00"
  capacity_hours: 11.5
```
