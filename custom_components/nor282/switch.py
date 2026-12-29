"""Generator mute switch and signal action."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.exceptions import ServiceValidationError

from .const import BANDS, OCTAVES
from .entity import Nor282Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([MuteSwitch(entry.runtime_data, "mute")])


class MuteSwitch(Nor282Entity, SwitchEntity):
    """On means muted."""

    @property
    def is_on(self):
        return self.coordinator.data.muted

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_command(lambda c: c.set_mute(True))

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_command(lambda c: c.set_mute(False))

    async def async_set_signal(self, source, frequency=None, band=None, octave_band_fraction=None):
        """Configure a generator with one API command. Preserve level and mute."""
        if source == "Sine":
            if octave_band_fraction is not None or (frequency is not None and band is not None):
                raise ServiceValidationError("Specify either a sine frequency or a band")
        elif source == "BandLimited":
            if frequency is not None or band is None or octave_band_fraction is None:
                raise ServiceValidationError(
                    "Select a band and octave fraction for band-limited noise"
                )
            if octave_band_fraction == 1 and BANDS[band] not in OCTAVES:
                raise ServiceValidationError("Choose an octave center index (2, 5, …, 29)")
        elif any(x is not None for x in (frequency, band, octave_band_fraction)):
            raise ServiceValidationError("This source takes no signal parameters")
        await self.coordinator.async_command(
            lambda c: c.set_source(
                source, frequency=frequency, band=band, octave_band_fraction=octave_band_fraction
            )
        )
