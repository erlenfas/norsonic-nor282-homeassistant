"""Nor282 mains power indication."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import Nor282ConfigEntry
from .const import MONITOR
from .entity import Nor282Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Nor282ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Show the mains status reported by the instrument."""
    coordinator = entry.runtime_data
    entities = [MainsSensor(coordinator, "mains")]
    if coordinator.profile != MONITOR:
        entities.append(Session(coordinator, "session"))
    async_add_entities(entities)


class MainsSensor(Nor282Entity, BinarySensorEntity):
    """Mains indication derived from the instrument power state."""

    _attr_device_class = BinarySensorDeviceClass.POWER

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.mains


class Session(Nor282Entity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def is_on(self):
        return self.coordinator.data.connected
