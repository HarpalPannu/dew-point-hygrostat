"""Number platform for configuring water tank capacity."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import DewPointHygrostatConfigEntry
from .const import MAX_TANK_CAPACITY_HOURS, MIN_TANK_CAPACITY_HOURS, STEP_TANK_CAPACITY_HOURS
from .controller import DewPointController


async def async_setup_entry(
    hass,
    entry: DewPointHygrostatConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Dew Point Hygrostat tank capacity config number entity."""
    controller = entry.runtime_data
    if controller.tank_tracking_enabled:
        async_add_entities([DewPointTankCapacityNumber(controller, entry.entry_id)])


class DewPointTankCapacityNumber(NumberEntity):
    """Number entity configuring rated water tank runtime capacity in hours."""

    _attr_has_entity_name = True
    _attr_translation_key = "tank_capacity"
    _attr_name = "Tank capacity"
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_native_min_value = MIN_TANK_CAPACITY_HOURS
    _attr_native_max_value = MAX_TANK_CAPACITY_HOURS
    _attr_native_step = STEP_TANK_CAPACITY_HOURS
    _attr_mode = NumberMode.BOX
    _attr_entity_category = EntityCategory.CONFIG
    _attr_should_poll = False
    _attr_icon = "mdi:timer-sand"

    def __init__(self, controller: DewPointController, entry_id: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{entry_id}_tank_capacity"
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._controller.tank_capacity_entity_id = self.entity_id
        self.async_on_remove(self._controller.register_listener(self._handle_update))
        self._controller.notify_listeners()

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> float:
        return self._controller.tank_capacity_hours

    async def async_set_native_value(self, value: float) -> None:
        await self._controller.async_set_tank_capacity(value)
