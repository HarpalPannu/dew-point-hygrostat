# Dew Point Hygrostat (`dew_point_hygrostat`)

A HACS-compatible Home Assistant helper integration that behaves like **Generic Hygrostat**, but drives your humidifier or dehumidifier switch from a **dew point sensor** (`°C` / `°F`) instead of a relative humidity (`%`) sensor.

Controlling moisture by dew point tracks absolute indoor moisture content regardless of room temperature swings.

## Features

- **Native Humidifier Entity (`humidifier.*`)**: Full Home Assistant humidifier/dehumidifier support (`on`, `off`, `humidifying`, `drying`, `idle`) with optional preset modes (`away`, `comfort`, `home`, `sleep`, `eco`, `boost`).
- **True Dew Point Setpoint Entity (`number.*`)**: Dedicated slider `number` entity calibrated cleanly in °C / °F with configurable `min`, `max`, and `step` (`0.5°C` default), plus service `dew_point_hygrostat.set_target_dew_point`.
- **Dew Point Delta Sensor (`sensor.*`)**: Live signed difference (`current_dew_point - target_dew_point`) for diagnostics and dashboard telemetry.
- **Hysteresis & Compressor/Plug Protection**: Independent `dry_tolerance` and `wet_tolerance` setpoints, `min_cycle_duration` with automatic deferred retry when cooldown expires, optional `keep_alive` interval, and optional `sensor_stale_duration` failsafe cutoff.
- **Optional Temperature/RH Bridging**: Optionally link `humidity_sensor` and `temperature_sensor` so standard HA humidifier dials convert RH% <-> Dew Point dynamically via the Magnus formula while storing exact dew point attributes for custom cards.
- **UI Config Flow & Options Flow**: 100% UI configurable — accepts any sensor (including template/ESPHome dew point sensors without a specific `device_class`).

## Installation

### HACS / Marketplace (Custom Repository)

1. Open **HACS / Marketplace** in Home Assistant → top-right menu (`⋮`) → **Custom repositories**.
2. Add `https://github.com/HarpalPannu/dew-point-hygrostat` with category **Integration**.
3. Download **Dew Point Hygrostat** and restart Home Assistant.
4. Go to **Settings → Devices & Services → Add Integration** (or **Helpers → Create Helper**) and select **Dew Point Hygrostat**.

### Manual Installation

1. Copy `custom_components/dew_point_hygrostat` into your Home Assistant `config/custom_components/` directory.
2. Restart Home Assistant.
3. Add **Dew Point Hygrostat** via **Settings → Devices & Services → Add Integration**.

## Entities Created

For an instance named **Dew Point Humidifier**:

| Entity | Description |
| :--- | :--- |
| `humidifier.dew_point_humidifier` | Main humidifier/dehumidifier control entity (`control_mode: dew_point`, live & target attributes) |
| `number.dew_point_humidifier_target_dew_point` | Target dew point setpoint slider (`°C` / `°F`) |
| `sensor.dew_point_humidifier_dew_point_delta` | Signed offset (`current_dew_point - target_dew_point`) |

## Service: `dew_point_hygrostat.set_target_dew_point`

```yaml
action: dew_point_hygrostat.set_target_dew_point
target:
  entity_id: humidifier.dew_point_humidifier
data:
  dew_point: 12.5
```
