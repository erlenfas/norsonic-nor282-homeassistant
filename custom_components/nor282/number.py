"""Generator output level and direct sine frequency."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfFrequency, UnitOfSoundPressure

from .entity import Nor282Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities([OutputLevel(coordinator, "level"), Frequency(coordinator, "frequency")])


class OutputLevel(Nor282Entity, NumberEntity):
    _attr_native_min_value = -72
    _attr_native_max_value = 0
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfSoundPressure.DECIBEL
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self):
        return self.coordinator.data.level

    async def async_set_native_value(self, value):
        await self.coordinator.async_command(lambda c: c.set_level(int(value)))


class Frequency(Nor282Entity, NumberEntity):
    _attr_native_min_value = 20
    _attr_native_max_value = 20000
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfFrequency.HERTZ
    _attr_mode = NumberMode.BOX

    @property
    def available(self):
        return super().available and self.coordinator.data.source == "Sine"

    @property
    def native_value(self):
        return self.coordinator.data.frequency

    async def async_set_native_value(self, value):
        await self.coordinator.async_command(lambda c: c.set_source("Sine", frequency=int(value)))
