"""Local monitoring and optional audio control for the Nor282."""

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service

from .const import CHANNEL, DOMAIN, MONITOR, REMOTE, SOURCES
from .coordinator import Nor282Coordinator

type Nor282ConfigEntry = ConfigEntry[Nor282Coordinator]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass, config):
    """Register actions once for all generator devices."""
    service.async_register_platform_entity_service(
        hass,
        DOMAIN,
        "set_signal",
        entity_domain="switch",
        func="async_set_signal",
        schema={
            vol.Required("source"): vol.In(SOURCES),
            vol.Optional("frequency"): vol.All(vol.Coerce(int), vol.Range(min=20, max=20000)),
            vol.Optional("band"): vol.All(vol.Coerce(int), vol.Range(min=0, max=30)),
            vol.Optional("octave_band_fraction"): vol.All(vol.Coerce(int), vol.In([1, 3])),
        },
    )
    return True


def _platforms(profile):
    platforms = [Platform.SENSOR, Platform.BINARY_SENSOR]
    if profile != MONITOR:
        platforms.append(Platform.BUTTON)
    if profile == REMOTE:
        platforms.extend((Platform.NUMBER, Platform.SELECT, Platform.SWITCH))
    if profile == CHANNEL:
        platforms.append(Platform.MEDIA_PLAYER)
    return platforms


async def async_setup_entry(hass: HomeAssistant, entry: Nor282ConfigEntry) -> bool:
    coordinator = Nor282Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, _platforms(coordinator.profile))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: Nor282ConfigEntry) -> bool:
    coordinator = entry.runtime_data
    if not await hass.config_entries.async_unload_platforms(entry, _platforms(coordinator.profile)):
        return False
    await coordinator.async_shutdown()
    return True
