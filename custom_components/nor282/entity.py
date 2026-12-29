"""Shared identity for Nor282 entities."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import Nor282Coordinator


class Nor282Entity(CoordinatorEntity[Nor282Coordinator]):
    """Group entities by serial number, independent of the device IP."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: Nor282Coordinator, key: str) -> None:
        """Register a single Nor282 device."""
        super().__init__(coordinator)
        status = coordinator.data
        self._attr_unique_id = f"{status.serial}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, status.serial)},
            name=f"Nor282 {status.serial}",
            manufacturer="Norsonic",
            model="Nor282",
            serial_number=status.serial,
            sw_version=None,
        )
