"""Explicit ownership of the Nor282 control session."""

from homeassistant.components.button import ButtonEntity

from .entity import Nor282Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities([Connect(coordinator, "connect"), Release(coordinator, "release")])


class Connect(Nor282Entity, ButtonEntity):
    async def async_press(self):
        await self.coordinator.async_command()


class Release(Nor282Entity, ButtonEntity):
    async def async_press(self):
        await self.coordinator.async_release()
