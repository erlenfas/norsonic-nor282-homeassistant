"""Serialize Nor282 commands and keep the single controller socket alive."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, replace
from functools import partial
from threading import Event

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from nor282 import Client, DeviceError, ProtocolError, discover

from .const import CHANNEL, DOMAIN, MONITOR, PROFILE, UPDATE_INTERVAL

_LOGGER = logging.getLogger(__name__)
IDLE_SECONDS = 60
ERRORS = (KeyError, OSError, DeviceError, ProtocolError, ValueError, RuntimeError)


@dataclass(frozen=True)
class Status:
    """Measurements plus the state of our own session."""

    serial: str
    battery: int | None = None
    mains: bool | None = None
    connected: bool = False
    muted: bool | None = None
    level: int | None = None
    source: str | None = None
    frequency: int | None = None
    band: int | None = None
    width: int | None = None
    eq: str | None = None
    duration: float | None = None


class MonitorError(Exception):
    """A setup or polling failure with a translation key."""


async def async_discover(
    hass: HomeAssistant, host: str | None = None, *, search_lan: bool = False
) -> list[dict]:
    """Serialize discovery because the client binds local UDP port 8500."""
    probe = partial(discover, timeout=2.0)
    if host and search_lan:
        # Keep the directed retry for networks that do not forward broadcasts.
        probe = partial(discover, timeout=2.0, broadcast_addresses=(host, "255.255.255.255"))
    elif host:
        probe = partial(discover, timeout=1.0, broadcast_addresses=(host,))

    lock = hass.data.setdefault(f"{DOMAIN}_discovery_lock", asyncio.Lock())
    async with lock:
        try:
            return await hass.async_add_executor_job(probe)
        except OSError as err:
            raise MonitorError("discovery_failed") from err


async def async_probe(hass, host, expected_serial, profile, *, rediscover=False):
    """Treat a saved IP as a hint, but check explicitly entered addresses strictly."""
    try:
        devices = await async_discover(hass, host)
    except MonitorError:
        if not rediscover or expected_serial is None:
            raise
        # An old subnet may have no route. Omit that destination from the LAN search.
        host = None
        devices = []
    device = next((item for item in devices if item["IPAddress"] == host), None)
    if expected_serial is not None:
        if device is not None and str(device["SerialNumber"]) != expected_serial:
            if not rediscover:
                raise MonitorError("wrong_device")
            device = None
        if device is None and rediscover:
            replies = await async_discover(hass, host, search_lan=True)
            matches = [item for item in replies if str(item["SerialNumber"]) == expected_serial]
            if len(matches) > 1:
                raise MonitorError("ambiguous_serial")
            device = matches[0] if matches else None
    if device is None:
        raise TimeoutError("no matching UDP discovery reply")
    if device.get("AccessMode") != ("CHANNEL" if profile == CHANNEL else "REMOTE"):
        raise MonitorError("wrong_channel" if profile == CHANNEL else "wrong_mode")
    if device.get("Connections"):
        raise MonitorError("busy")
    return device


def _open(stack, device):
    client = stack.enter_context(
        Client(device["IPAddress"], port=device["TCPPort"], mode=device["AccessMode"], timeout=3.0)
    )
    if client.get_identity().get("SerialNumber") != device["SerialNumber"]:
        raise MonitorError("wrong_device")
    return client


def _snapshot(client, serial, profile, connected=False):
    power = client.get_battery_status()
    status = Status(serial, power["BatteryLevel"], power["OnMains"], connected)
    if profile == MONITOR:
        return status
    status = replace(status, muted=client.get_mute(), level=client.get_level())
    if profile == CHANNEL:
        return status
    source = client.get_source()
    return replace(
        status,
        source=source["SourceType"],
        frequency=source.get("Frequency"),
        band=source.get("Band"),
        width=source.get("OctaveBandFraction"),
        eq=client.get_eq()["EQType"],
    )


def read_status(device, profile):
    """Read a verified instrument on a worker thread, without opening idle playback."""
    serial = str(device["SerialNumber"])
    # A CHANNEL disconnect can stop audio and erase temporary files.
    if profile == CHANNEL:
        return Status(serial)
    with ExitStack() as stack:
        return _snapshot(_open(stack, device), serial, profile)


def stop_audio(client):
    client.set_mute(True)
    client.stop_playback()


class Nor282Coordinator(DataUpdateCoordinator[Status]):
    """Short monitoring reads, one worker per interactive session."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )
        self.profile = entry.data.get(PROFILE, MONITOR)
        self._lock = asyncio.Lock()
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix=DOMAIN)
        self._stack = ExitStack()
        self._client = None
        self._timer = None
        self._deadline = 0.0
        self._end = None
        self._closed = False
        self._cancel_play = Event()
        entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._on_stop))

    async def _find_device(self):
        entry = self.config_entry
        return await async_probe(
            self.hass, entry.data[CONF_HOST], entry.unique_id, self.profile, rediscover=True
        )

    def _remember_host(self, device):
        entry = self.config_entry
        host = device["IPAddress"]
        if host != entry.data[CONF_HOST]:
            self.hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_HOST: host})

    async def _on_stop(self, event):
        await self.async_shutdown()

    async def async_shutdown(self):
        self._cancel_play.set()
        await super().async_shutdown()
        async with self._lock:
            if not self._closed:
                self._closed = True
                await self._close()
                self._worker.shutdown(wait=False)

    async def _run(self, func, *args):
        return await self.hass.loop.run_in_executor(self._worker, func, *args)

    async def _close(self):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self._end = None
        self._client = None
        if self.profile != MONITOR:
            await self._run(self._stack.close)

    async def _release(self):
        await self._close()
        status = self.data
        if self.profile == CHANNEL:
            status = Status(status.serial)
        self.async_set_updated_data(replace(status, connected=False))

    def begin_playback(self) -> Event:
        """Let Stop or a newer announcement supersede conversion or upload."""
        self._cancel_play.set()
        self._cancel_play = Event()
        return self._cancel_play

    async def async_release(self):
        self._cancel_play.set()
        async with self._lock:
            if self._client:
                try:
                    if self._end is not None:
                        await self._run(stop_audio, self._client)
                except ERRORS as err:
                    raise HomeAssistantError(f"Could not confirm playback stop ({err})") from err
                finally:
                    await self._release()

    def _schedule(self):
        if not self._timer:
            delay = 1 if self._end is None else min(1, max(0, self._end - self.hass.loop.time()))
            self._timer = self.hass.loop.call_later(delay, self._tick)

    def _tick(self):
        self._timer = None
        self.hass.async_create_task(self._heartbeat())

    async def _heartbeat(self):
        async with self._lock:
            if not self._client:
                return
            now = self.hass.loop.time()
            try:
                if self._end is not None and now >= self._end:
                    await self._run(stop_audio, self._client)
                    await self._release()
                    return
                if self._end is None and now >= self._deadline:
                    await self._release()
                    return
                await self._run(self._client.keep_alive)
                self._schedule()
            except ERRORS as err:
                await self._close()
                self.async_set_update_error(UpdateFailed(str(err)))

    async def _refresh_session(self):
        status = await self._run(_snapshot, self._client, self.data.serial, self.profile, True)
        return replace(status, duration=self.data.duration if self._end is not None else None)

    async def async_command(
        self, command=None, *, duration=None, cancelled=None, playing_only=False
    ):
        """Execute once and read back. Never retry an ambiguous write."""
        async with self._lock:
            if playing_only and self._end is None:
                return
            if cancelled and cancelled.is_set():
                return
            if self._closed or self.profile == MONITOR:
                raise HomeAssistantError("Nor282 control is disabled")
            try:
                if self._client is None:
                    device = await self._find_device()
                    self._client = await self._run(_open, self._stack, device)
                    self._remember_host(device)
                if command:
                    await self._run(command, self._client)
                if cancelled and cancelled.is_set():
                    await self._release()
                    return
                self._deadline = self.hass.loop.time() + IDLE_SECONDS
                if duration is not None:
                    self._end = self.hass.loop.time() + duration + 0.25
                    if self._timer:
                        self._timer.cancel()
                        self._timer = None
                status = await self._refresh_session()
                self.async_set_updated_data(
                    replace(status, duration=duration) if duration is not None else status
                )
                self._schedule()
            except (MonitorError, *ERRORS, asyncio.CancelledError) as err:
                await self._close()
                if isinstance(err, asyncio.CancelledError):
                    raise
                self.async_set_update_error(UpdateFailed(str(err)))
                raise HomeAssistantError(f"Nor282 command failed ({err})") from err

    async def _async_update_data(self) -> Status:
        async with self._lock:
            try:
                if self._client:
                    return await self._refresh_session()
                device = await self._find_device()
                try:
                    status = await self.hass.async_add_executor_job(
                        read_status, device, self.profile
                    )
                except OSError:
                    # Retry only a failed TCP read. Discovery already has its own retry.
                    if self.data is None or not self.last_update_success:
                        raise
                    device = await self._find_device()
                    status = await self.hass.async_add_executor_job(
                        read_status, device, self.profile
                    )
                self._remember_host(device)
                return status
            except (MonitorError, *ERRORS) as err:
                await self._close()
                reason = str(err) or type(err).__name__
                raise UpdateFailed(f"Nor282 status unavailable ({reason})") from err
