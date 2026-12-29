"""Generator selection and source-specific parameters."""

from homeassistant.components.select import SelectEntity

from .const import BANDS, OCTAVES, PRESETS, SOURCES
from .entity import Nor282Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    coordinator = entry.runtime_data
    async_add_entities(
        [
            Source(coordinator, "source"),
            Equalizer(coordinator, "eq"),
            Band(coordinator, "band"),
            Width(coordinator, "width"),
        ]
    )


class Source(Nor282Entity, SelectEntity):
    _attr_options = SOURCES

    @property
    def current_option(self):
        return self.coordinator.data.source

    async def async_select_option(self, option):
        await self.coordinator.async_command(lambda c: c.set_source(option))


class Equalizer(Nor282Entity, SelectEntity):
    _attr_options = PRESETS

    @property
    def current_option(self):
        return self.coordinator.data.eq

    async def async_select_option(self, option):
        await self.coordinator.async_command(lambda c: c.set_eq(option))


class Band(Nor282Entity, SelectEntity):
    @property
    def available(self):
        return super().available and self.coordinator.data.source in ("Sine", "BandLimited")

    @property
    def options(self):
        return OCTAVES if self.coordinator.data.width == 1 else BANDS

    @property
    def current_option(self):
        band = self.coordinator.data.band
        return BANDS[band] if band is not None and 0 <= band < len(BANDS) else None

    async def async_select_option(self, option):
        source = self.coordinator.data.source
        await self.coordinator.async_command(
            lambda c: c.set_source(source, band=BANDS.index(option))
        )


class Width(Nor282Entity, SelectEntity):
    _attr_options = ["Octave", "Third octave"]

    @property
    def available(self):
        return super().available and self.coordinator.data.source == "BandLimited"

    @property
    def current_option(self):
        return {1: "Octave", 3: "Third octave"}.get(self.coordinator.data.width)

    async def async_select_option(self, option):
        width = 1 if option == "Octave" else 3
        band = self.coordinator.data.band
        if width == 1:
            band = min(range(2, 31, 3), key=lambda idx: abs(idx - band))
        await self.coordinator.async_command(
            lambda c: c.set_source("BandLimited", band=band, octave_band_fraction=width)
        )
