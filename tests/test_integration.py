"""Run the custom component in Home Assistant without a physical instrument."""

import tempfile
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from homeassistant import auth, bootstrap, config_entries, loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

DOMAIN = "nor282"
HOST = "192.0.2.42"
SERIAL = 282001


class IntegrationTest(IsolatedAsyncioTestCase):
    """Use real config flows, entity platforms and state handling."""

    async def asyncSetUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        source = Path(__file__).resolve().parents[1] / "custom_components"
        (Path(folder) / "custom_components").symlink_to(source, target_is_directory=True)
        self.hass = hass = HomeAssistant(folder)
        loader.async_setup(hass)
        # Exercise the real media and TTS platforms without opening a network listener.
        self.enterContext(
            patch("homeassistant.components.http.server.HomeAssistantHTTP.async_bind")
        )
        self.enterContext(
            patch("homeassistant.components.http.async_get_source_ip", return_value="127.0.0.1")
        )
        hass.config.skip_pip = True
        hass.config_entries = config_entries.ConfigEntries(hass, {})
        self.assertIn(DOMAIN, await loader.async_get_custom_components(hass))
        self.assertTrue(await bootstrap.async_load_base_functionality(hass))
        hass.auth = await auth.auth_manager_from_config(hass, [], [])
        self.addAsyncCleanup(hass.async_stop, force=True)
        self.flow = hass.config_entries.flow
        self.device = {
            "Type": "Nor282",
            "SerialNumber": SERIAL,
            "IPAddress": HOST,
            "TCPPort": 28200,
            "AccessMode": "REMOTE",
            "Connections": [],
        }
        module = "custom_components.nor282.coordinator"
        self.discover = self.enterContext(
            patch(f"{module}.discover", autospec=True, return_value=[self.device])
        )
        self.client = self.enterContext(patch(f"{module}.Client", autospec=True, spec_set=True))
        self.connection = self.client.return_value
        self.connection.__enter__.return_value = self.connection
        # asyncio can mistake the autospecced method for a coroutine in run_in_executor.
        self.connection.keep_alive = Mock()
        self.connection.get_identity.return_value = self.device
        self.read = self.connection.get_battery_status
        self.read.return_value = {"BatteryLevel": 99, "OnMains": True}

    async def begin(self, data):
        return await self.flow.async_init(DOMAIN, context={"source": "user"}, data=data)

    async def test_setup_and_poll(self):
        self.device["TCPPort"] = 31234
        result = await self.begin({"host": HOST})
        self.assertEqual(self.client.call_args.kwargs["port"], self.device["TCPPort"])
        self.assertEqual(result["type"], "create_entry")
        await self.hass.async_block_till_done()
        entry = result["result"]
        self.assertEqual(entry.unique_id, str(SERIAL))
        self.assertEqual(entry.state, config_entries.ConfigEntryState.LOADED)
        device = dr.async_get(self.hass).async_get_device_by_identifier(
            (DOMAIN, str(SERIAL)), entry.entry_id
        )
        self.assertIsNone(device.sw_version)
        self.assertEqual(device.manufacturer, "Norsonic")
        entities = er.async_entries_for_config_entry(er.async_get(self.hass), entry.entry_id)
        self.assertEqual(len(entities), 2)
        self.assertEqual({e.device_id for e in entities}, {device.id})
        ids = {e.domain: e.entity_id for e in entities}

        def states():
            return tuple(self.hass.states.get(ids[d]).state for d in ("sensor", "binary_sensor"))

        self.assertEqual(states(), ("99", "on"))
        self.assertEqual(self.hass.states.get(ids["sensor"]).attributes["unit_of_measurement"], "%")
        self.assertEqual(
            self.hass.states.get(ids["binary_sensor"]).attributes["device_class"],
            "power",
        )
        self.read.reset_mock()
        self.read.return_value = {"BatteryLevel": 0, "OnMains": False}
        await entry.runtime_data.async_refresh()
        self.read.assert_called_once_with()
        self.assertEqual(states(), ("0", "off"))

        self.read.reset_mock()
        self.read.side_effect = TimeoutError()
        with self.assertLogs("custom_components.nor282.coordinator", level="ERROR") as logs:
            await entry.runtime_data.async_refresh()
        self.assertIn("TimeoutError", logs.output[0])
        self.assertEqual(self.read.call_count, 2)
        self.assertEqual(states(), ("unavailable", "unavailable"))
        self.read.side_effect = None
        await entry.runtime_data.async_refresh()
        self.assertEqual(states(), ("0", "off"))

        duplicate = await self.begin({"host": HOST})
        self.assertEqual(duplicate["reason"], "already_configured")
        self.assertTrue(await self.hass.config_entries.async_unload(entry.entry_id))
        self.assertEqual(entry.state, config_entries.ConfigEntryState.NOT_LOADED)
        self.assertEqual(states(), ("unavailable", "unavailable"))

    async def test_clear_previous_device_version(self):
        result = await self.begin({"host": HOST})
        await self.hass.async_block_till_done()
        entry = result["result"]
        self.addAsyncCleanup(self.hass.config_entries.async_unload, entry.entry_id)
        registry = dr.async_get(self.hass)
        device = registry.async_get_device_by_identifier((DOMAIN, str(SERIAL)), entry.entry_id)
        registry.async_update_device(device.id, sw_version="previous")
        await self.hass.config_entries.async_reload(entry.entry_id)
        self.assertIsNone(registry.async_get(device.id).sw_version)
        self.assertEqual(entry.runtime_data.data.battery, 99)
        self.assertIs(entry.runtime_data.data.mains, True)

    async def test_discovery_and_reconfigure(self):
        result = await self.begin({})
        self.assertEqual(result["step_id"], "select")
        self.client.assert_not_called()
        result = await self.flow.async_configure(result["flow_id"], {"host": HOST})
        self.assertEqual(result["type"], "create_entry")
        await self.hass.async_block_till_done()
        entry = result["result"]
        new_host = "192.0.2.44"
        self.device.update(IPAddress=new_host, SerialNumber=SERIAL + 1)
        flow = await self.flow.async_init(
            DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        result = await self.flow.async_configure(flow["flow_id"], {"host": new_host})
        self.assertEqual(result["errors"], {"base": "wrong_device"})
        self.device["SerialNumber"] = SERIAL
        result = await self.flow.async_configure(flow["flow_id"], {"host": new_host})
        self.assertEqual(result["reason"], "reconfigure_successful")
        await self.hass.async_block_till_done()
        self.assertEqual(entry.data["host"], new_host)
        self.assertEqual(entry.state, config_entries.ConfigEntryState.LOADED)
        await self.hass.config_entries.async_unload(entry.entry_id)

    async def test_refuse_busy_or_channel(self):
        self.device["AccessMode"] = "CHANNEL"
        result = await self.begin({"host": HOST})
        self.assertEqual(result["errors"], {"base": "wrong_mode"})
        self.device.update(AccessMode="REMOTE", Connections=["192.0.2.100"])
        result = await self.flow.async_configure(result["flow_id"], {"host": HOST})
        self.assertEqual(result["errors"], {"base": "busy"})
        self.client.assert_not_called()

    async def test_discovery_errors(self):
        result = await self.begin({"host": "bad-ip"})
        self.assertEqual(result["errors"], {"base": "invalid_host"})
        self.discover.return_value = []
        result = await self.flow.async_configure(result["flow_id"], {})
        self.assertEqual(result["errors"], {"base": "no_devices"})
        result = await self.flow.async_configure(result["flow_id"], {"host": HOST})
        self.assertEqual(result["errors"], {"base": "cannot_connect"})
        self.discover.side_effect = OSError()
        result = await self.flow.async_configure(result["flow_id"], {})
        self.assertEqual(result["errors"], {"base": "discovery_failed"})
        self.client.assert_not_called()

    async def test_unexpected_tcp_identity(self):
        self.connection.get_identity.return_value = dict(self.device, SerialNumber=SERIAL + 1)
        result = await self.begin({"host": HOST})
        self.assertEqual(result["errors"], {"base": "wrong_device"})
        self.read.assert_not_called()
        self.client.return_value.__exit__.assert_called_once()

    async def test_lost_device_on_poll(self):
        result = await self.begin({"host": HOST})
        await self.hass.async_block_till_done()
        entry = result["result"]
        self.client.reset_mock()
        self.device["AccessMode"] = "CHANNEL"
        with self.assertLogs("custom_components.nor282.coordinator", level="ERROR"):
            await entry.runtime_data.async_refresh()
        self.assertFalse(entry.runtime_data.last_update_success)
        self.client.assert_not_called()
        await self.hass.config_entries.async_unload(entry.entry_id)

    async def controls(self, profile):
        c = self.connection
        c.get_source.return_value = {"SourceType": "Off"}
        c.get_eq.return_value = {"EQType": "Flat"}
        c.get_mute.return_value = True
        c.get_level.return_value = -45
        self.device["AccessMode"] = profile.upper()
        result = await self.begin({"host": HOST, "profile": profile})
        self.assertEqual(result["type"], "create_entry", result)
        await self.hass.async_block_till_done()
        entry = result["result"]
        self.assertEqual(entry.state, config_entries.ConfigEntryState.LOADED)
        self.addAsyncCleanup(self.hass.config_entries.async_unload, entry.entry_id)
        self.ids = {
            e.unique_id.split("_", 1)[1]: e.entity_id
            for e in er.async_entries_for_config_entry(er.async_get(self.hass), entry.entry_id)
        }
        self.client.reset_mock()
        return entry.runtime_data

    async def call(self, action, key, **kwargs):
        domain, service = action.split(".")
        await self.hass.services.async_call(
            domain, service, {"entity_id": self.ids[key], **kwargs}, blocking=True
        )

    def state(self, key):
        return self.hass.states.get(self.ids[key]).state

    async def test_moved_monitor_survives_reload(self):
        entry = (await self.begin({"host": HOST}))["result"]
        await self.hass.async_block_till_done()
        self.addAsyncCleanup(self.hass.config_entries.async_unload, entry.entry_id)
        original_ids = set(self.hass.states.async_entity_ids())
        new_host = "192.0.2.77"
        moved = dict(self.device, IPAddress=new_host, TCPPort=30282)
        other = dict(self.device, SerialNumber=SERIAL + 1)
        self.discover.reset_mock()
        self.client.reset_mock()
        self.discover.side_effect = [[], [other, moved]]
        await self.hass.config_entries.async_reload(entry.entry_id)
        self.assertEqual(entry.state, config_entries.ConfigEntryState.LOADED)
        self.assertEqual(entry.unique_id, str(SERIAL))
        self.assertEqual(entry.data["host"], new_host)
        self.assertEqual(set(self.hass.states.async_entity_ids()), original_ids)
        self.client.assert_called_once_with(new_host, port=30282, mode="REMOTE", timeout=3.0)
        self.assertEqual(self.discover.call_count, 2)
        self.assertIn("255.255.255.255", self.discover.call_args.kwargs["broadcast_addresses"])

        self.discover.reset_mock()
        self.discover.side_effect = None
        self.discover.return_value = [moved]
        await entry.runtime_data.async_refresh()
        self.discover.assert_called_once_with(timeout=1.0, broadcast_addresses=(new_host,))

    async def test_unreachable_old_subnet(self):
        coord = await self.controls("remote")
        moved = dict(self.device, IPAddress="198.51.100.17")
        self.discover.side_effect = [OSError("Network unreachable"), [moved]]
        await coord.async_refresh()
        self.assertTrue(coord.last_update_success)
        self.assertEqual(coord.config_entry.data["host"], moved["IPAddress"])
        self.discover.assert_called_with(timeout=2.0)
        self.client.assert_called_once_with(
            moved["IPAddress"], port=28200, mode="REMOTE", timeout=3.0
        )

    async def test_reassigned_address_on_command(self):
        coord = await self.controls("remote")
        other = dict(self.device, SerialNumber=SERIAL + 1)
        moved = dict(self.device, IPAddress="192.0.2.77", TCPPort=30282)
        self.discover.side_effect = [[other], [other, moved]]
        await self.call("switch.turn_on", "mute")
        self.client.assert_called_once_with("192.0.2.77", port=30282, mode="REMOTE", timeout=3.0)
        self.connection.set_mute.assert_called_once_with(True)
        self.assertEqual(coord.config_entry.data["host"], "192.0.2.77")
        self.assertEqual(coord.config_entry.data["profile"], "remote")

    async def test_moved_idle_playback_uses_discovery_only(self):
        coord = await self.controls("channel")
        moved = dict(self.device, IPAddress="192.0.2.77")
        self.discover.side_effect = [[], [moved], [moved]]
        await coord.async_refresh()
        self.assertTrue(coord.last_update_success)
        self.assertEqual(coord.config_entry.data["host"], "192.0.2.77")
        self.client.assert_not_called()
        await coord.async_command()
        self.client.assert_called_once_with("192.0.2.77", port=28200, mode="CHANNEL", timeout=3.0)

    async def test_reject_unconfirmed_moves(self):
        coord = await self.controls("remote")
        moved = dict(self.device, IPAddress="192.0.2.77")
        other = dict(self.device, SerialNumber=SERIAL + 1)
        for replies in (
            [other],
            [moved, dict(moved, IPAddress="192.0.2.78")],
            [dict(moved, Connections=["192.0.2.10"])],
            [dict(moved, AccessMode="CHANNEL")],
        ):
            with self.subTest(replies=replies):
                self.discover.side_effect = [[other], replies]
                await coord.async_refresh()
                self.assertFalse(coord.last_update_success)
                self.assertEqual(coord.config_entry.data["host"], HOST)
                self.client.assert_not_called()

        self.discover.side_effect = [[], [moved]]
        self.connection.get_identity.return_value = other
        await coord.async_refresh()
        self.client.assert_called_once()
        self.read.assert_not_called()
        self.assertFalse(coord.last_update_success)
        self.assertEqual(coord.config_entry.data["host"], HOST)

        self.discover.side_effect = [[], [moved]]
        self.connection.get_identity.return_value = moved
        await coord.async_refresh()
        self.assertEqual(self.state("mains"), "on")
        self.assertEqual(coord.config_entry.data["host"], "192.0.2.77")

    async def test_reconfigure_profile_with_stale_address(self):
        coord = await self.controls("remote")
        entry = coord.config_entry
        moved = dict(self.device, IPAddress="192.0.2.77", AccessMode="CHANNEL")
        self.discover.side_effect = [[], [moved], [moved]]
        flow = await self.flow.async_init(
            DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        result = await self.flow.async_configure(
            flow["flow_id"], {"host": HOST, "profile": "channel"}
        )
        self.assertEqual(result["reason"], "reconfigure_successful")
        await self.hass.async_block_till_done()
        self.assertEqual(entry.data["host"], moved["IPAddress"])
        self.assertEqual(entry.runtime_data.profile, "channel")
        self.assertEqual(entry.unique_id, str(SERIAL))
        self.client.assert_not_called()

    async def test_selection_checks_original_serial(self):
        result = await self.begin({})
        self.discover.return_value = [dict(self.device, SerialNumber=SERIAL + 1)]
        result = await self.flow.async_configure(result["flow_id"], {"host": HOST})
        self.assertEqual(result["errors"], {"base": "wrong_device"})
        self.client.assert_not_called()

    async def test_missed_discovery_does_not_interrupt_power(self):
        coord = await self.controls("remote")
        self.discover.reset_mock()
        self.discover.side_effect = [[], [self.device]]
        self.read.return_value = {"BatteryLevel": 98, "OnMains": False}
        with self.assertNoLogs("custom_components.nor282.coordinator", level="ERROR"):
            await coord.async_refresh()
        self.assertEqual(self.discover.call_count, 2)
        self.client.assert_called_once()
        self.assertEqual(self.state("battery"), "98")
        self.assertEqual(self.state("mains"), "off")

    async def test_timeout_rechecks_controller_before_retry(self):
        coord = await self.controls("remote")
        self.discover.reset_mock()
        self.read.side_effect = [TimeoutError(), {"BatteryLevel": 97, "OnMains": True}]
        await coord.async_refresh()
        self.assertEqual(self.discover.call_count, 2)
        self.assertEqual(self.connection.__exit__.call_count, 2)
        self.assertEqual(self.state("mains"), "on")
        self.assertEqual(self.state("battery"), "97")

        self.client.reset_mock()
        self.discover.side_effect = [[self.device], [dict(self.device, Connections=[HOST])]]
        self.read.side_effect = ConnectionResetError()
        with self.assertLogs("custom_components.nor282.coordinator", level="ERROR"):
            await coord.async_refresh()
        self.client.assert_called_once()
        self.assertEqual(self.state("mains"), "unavailable")

    async def test_discovery_failure_and_recovery(self):
        coord = await self.controls("remote")
        self.discover.reset_mock()
        self.discover.return_value = []
        with self.assertLogs("custom_components.nor282.coordinator", level="ERROR") as logs:
            await coord.async_refresh()
        self.assertIn("UDP discovery", logs.output[0])
        self.assertEqual(self.discover.call_count, 2)
        self.client.assert_not_called()
        self.assertEqual(self.state("mains"), "unavailable")
        self.assertEqual(self.state("battery"), "unavailable")
        self.discover.return_value = [self.device]
        await coord.async_refresh()
        self.assertEqual(self.state("mains"), "on")
        self.assertEqual(self.state("battery"), "99")

    async def test_active_poll_timeout_does_not_reconnect(self):
        coord = await self.controls("remote")
        await self.call("button.press", "connect")
        self.discover.reset_mock()
        self.client.reset_mock()
        self.read.side_effect = TimeoutError()
        with self.assertLogs("custom_components.nor282.coordinator", level="ERROR"):
            await coord.async_refresh()
        self.read.assert_called_once_with()
        self.discover.assert_not_called()
        self.client.assert_not_called()
        self.connection.__exit__.assert_called_once()
        self.assertEqual(self.state("session"), "unavailable")
        self.assertEqual(self.state("mains"), "unavailable")

    async def test_generator_session(self):
        coord = await self.controls("remote")
        self.assertEqual(self.state("frequency"), "unavailable")
        c = self.connection
        c.get_source.return_value = {"SourceType": "Sine", "Frequency": 440, "Band": -1}
        await self.call("nor282.set_signal", "mute", source="Sine", frequency=440)
        c.set_source.assert_called_once_with(
            "Sine", frequency=440, band=None, octave_band_fraction=None
        )
        self.assertEqual(float(self.state("frequency")), 440)
        self.assertEqual(self.state("session"), "on")
        await self.call("number.set_value", "frequency", value=1000)
        c.set_source.assert_called_with("Sine", frequency=1000)
        await self.call("select.select_option", "eq", option="User2")
        c.set_eq.assert_called_with("User2")
        c.get_level.return_value = -70
        await self.call("number.set_value", "level", value=-72)
        c.set_level.assert_called_with(-72)
        self.assertEqual(float(self.state("level")), -70)
        c.set_mute.assert_not_called()
        await self.call("switch.turn_on", "mute")
        c.set_mute.assert_called_once_with(True)
        await coord._heartbeat()
        c.keep_alive.assert_called_once()
        coord._deadline = 0
        await coord.async_refresh()
        self.client.assert_called_once()
        await coord._heartbeat()
        self.assertEqual(self.state("session"), "off")
        self.client.return_value.__exit__.assert_called_once()

    async def test_band_controls(self):
        from homeassistant.exceptions import ServiceValidationError

        await self.controls("remote")
        with self.assertRaises(ServiceValidationError):
            await self.call(
                "nor282.set_signal", "mute", source="BandLimited", band=0, octave_band_fraction=1
            )
        self.client.assert_not_called()
        c = self.connection
        c.get_source.return_value = {
            "SourceType": "BandLimited",
            "Band": 17,
            "OctaveBandFraction": 3,
        }
        await self.call(
            "nor282.set_signal", "mute", source="BandLimited", band=17, octave_band_fraction="3"
        )
        self.assertEqual(self.state("band"), "1000")
        await self.call("select.select_option", "width", option="Octave")
        c.set_source.assert_called_with("BandLimited", band=17, octave_band_fraction=1)
        await self.call("button.press", "release")
        self.assertEqual(self.state("session"), "off")

    async def test_no_write_retry(self):
        from homeassistant.exceptions import HomeAssistantError

        coord = await self.controls("remote")
        self.connection.set_level.side_effect = TimeoutError()
        with (
            self.assertLogs("custom_components.nor282.coordinator", level="ERROR"),
            self.assertRaises(HomeAssistantError),
        ):
            await self.call("number.set_value", "level", value=-60)
        self.assertIsNone(coord._timer)
        self.assertEqual(self.state("session"), "unavailable")
        await coord.async_refresh()
        self.assertEqual(self.state("session"), "off")
        self.connection.set_level.assert_called_once()

    async def test_channel_stays_disconnected(self):
        self.device["AccessMode"] = "CHANNEL"
        result = await self.begin({"host": HOST, "profile": "channel"})
        await self.hass.async_block_till_done()
        entry = result["result"]
        await entry.runtime_data.async_refresh()
        self.client.assert_not_called()
        self.assertIsNone(entry.runtime_data.data.battery)
        self.assertIsNone(entry.runtime_data.data.mains)
        await self.hass.config_entries.async_unload(entry.entry_id)

    @staticmethod
    def silence():
        import io
        import wave

        data = io.BytesIO()
        with wave.open(data, "wb") as stream:
            stream.setparams((2, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(bytes(2 * 2 * 16000 * 2))
        return data.getvalue()

    async def test_wav(self):
        from homeassistant.exceptions import ServiceValidationError

        coord = await self.controls("channel")
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.hass.config.media_dirs = {"local": folder}
        path = Path(folder, "speech.wav")
        await self.hass.async_add_executor_job(path.write_bytes, self.silence())

        async def play(media):
            await self.call(
                "media_player.play_media",
                "player",
                media_content_type="music",
                media_content_id=media,
            )

        for invalid in ["https://example.org/a.wav", "media-source://media_source/local/../a.wav"]:
            with self.assertRaises(ServiceValidationError):
                await play(invalid)
        self.client.assert_not_called()
        c = self.connection
        uploaded = []
        c.upload_playback_file.side_effect = lambda path, name: uploaded.append(
            Path(path).read_bytes()
        )
        await play("media-source://media_source/local/speech.wav")
        data = uploaded[0]
        self.assertEqual(data[36:40], b"data")
        self.assertEqual(len(data), 44 + 44100 * 2 * 2)
        self.assertEqual(data[20:24], b"\x01\x00\x01\x00")
        self.assertEqual(int.from_bytes(data[24:28], "little"), 44100)
        self.assertEqual(int.from_bytes(data[34:36], "little"), 16)
        c.set_level.assert_called_with(-40)
        c.start_playback.assert_called_with("ha.wav")
        self.assertEqual(self.state("player"), "playing")
        await self.call("media_player.volume_mute", "player", is_volume_muted=True)
        c.set_mute.assert_called_with(True)
        coord._deadline = 0
        await coord._heartbeat()
        c.keep_alive.assert_called_once()
        coord._end = 0
        await coord._heartbeat()
        self.assertEqual(self.state("player"), "idle")
        self.assertEqual(self.state("session"), "off")
        self.assertEqual(c.stop_playback.call_count, 2)
        self.assertIsNone(coord._timer)

    async def test_tts(self):
        from homeassistant import setup
        from homeassistant.components import tts
        from homeassistant.components.tts.const import DATA_COMPONENT

        await self.controls("channel")
        self.assertTrue(await setup.async_setup_component(self.hass, "tts", {}))
        audio = self.silence()

        class Speech(tts.TextToSpeechEntity):
            _attr_default_language = "en"
            _attr_supported_languages = ["en"]
            _attr_name = "Test speech"

            async def async_get_tts_audio(self, message, language, options):
                return "wav", audio

        provider = Speech()
        await self.hass.data[DATA_COMPONENT].async_add_entities([provider])
        await self.hass.services.async_call(
            "tts",
            "speak",
            {
                "entity_id": provider.entity_id,
                "media_player_entity_id": self.ids["player"],
                "message": "Test",
                "options": {
                    "preferred_format": "wav",
                    "preferred_sample_rate": 44100,
                    "preferred_sample_channels": 1,
                    "preferred_sample_bytes": 2,
                },
                "cache": False,
            },
            blocking=True,
        )
        self.connection.start_playback.assert_called_once_with("ha.wav")
        await self.call("media_player.media_stop", "player")
        self.assertEqual(self.state("player"), "idle")

    async def test_stop_during_upload(self):
        import asyncio
        import threading

        coord = await self.controls("channel")
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.hass.config.media_dirs = {"local": folder}
        await self.hass.async_add_executor_job(Path(folder, "test.wav").write_bytes, self.silence())
        uploading = asyncio.Event()
        finish = threading.Event()

        def upload(path, name):
            self.hass.loop.call_soon_threadsafe(uploading.set)
            finish.wait(3)

        self.connection.upload_playback_file.side_effect = upload
        play = asyncio.create_task(
            self.call(
                "media_player.play_media",
                "player",
                media_content_type="music",
                media_content_id="media-source://media_source/local/test.wav",
            )
        )
        await asyncio.wait_for(uploading.wait(), 3)
        stop = asyncio.create_task(self.call("media_player.media_stop", "player"))
        try:
            async with asyncio.timeout(2):
                while not coord._cancel_play.is_set():
                    await asyncio.sleep(0.01)
        finally:
            finish.set()
        await asyncio.gather(play, stop)
        self.connection.start_playback.assert_not_called()
        self.connection.set_mute.assert_called_once_with(True)
        self.assertEqual(self.state("session"), "off")

    async def test_keep_alive_failure_and_unload(self):
        coord = await self.controls("remote")
        await self.call("button.press", "connect")
        self.connection.keep_alive.side_effect = ConnectionResetError("lost")
        with self.assertLogs("custom_components.nor282.coordinator", level="ERROR"):
            await coord._heartbeat()
        self.assertEqual(self.state("session"), "unavailable")
        self.assertIsNone(coord._timer)
        await coord.async_refresh()
        await self.call("button.press", "connect")
        self.client.reset_mock()
        await coord.async_shutdown()
        self.client.return_value.__exit__.assert_called_once()
        self.assertIsNone(coord._timer)

    async def test_busy_and_identity_on_command(self):
        from homeassistant.exceptions import HomeAssistantError

        coord = await self.controls("remote")
        self.device["Connections"] = ["192.0.2.99"]
        with (
            self.assertLogs("custom_components.nor282.coordinator", level="ERROR"),
            self.assertRaises(HomeAssistantError),
        ):
            await self.call("switch.turn_off", "mute")
        self.client.assert_not_called()
        self.device["Connections"] = []
        await coord.async_refresh()
        self.client.reset_mock()
        self.connection.get_identity.return_value = dict(self.device, SerialNumber=SERIAL + 1)
        with (
            self.assertLogs("custom_components.nor282.coordinator", level="ERROR"),
            self.assertRaises(HomeAssistantError),
        ):
            await self.call("switch.turn_off", "mute")
        self.connection.set_mute.assert_not_called()
        self.client.return_value.__exit__.assert_called_once()

    async def test_reconfigure_profile(self):
        result = await self.begin({"host": HOST})
        await self.hass.async_block_till_done()
        entry = result["result"]
        self.addAsyncCleanup(self.hass.config_entries.async_unload, entry.entry_id)
        flow = await self.flow.async_init(
            DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
        )
        result = await self.flow.async_configure(
            flow["flow_id"], {"host": HOST, "profile": "channel"}
        )
        self.assertEqual(result["errors"], {"base": "wrong_channel"})
        self.device["AccessMode"] = "CHANNEL"
        self.client.reset_mock()
        result = await self.flow.async_configure(
            flow["flow_id"], {"host": HOST, "profile": "channel"}
        )
        self.assertEqual(result["reason"], "reconfigure_successful")
        await self.hass.async_block_till_done()
        self.assertEqual(entry.runtime_data.profile, "channel")
        self.client.assert_not_called()
        self.assertEqual(len(self.hass.states.async_entity_ids("media_player")), 1)

    async def test_metadata_and_size(self):
        from homeassistant.exceptions import ServiceValidationError

        from custom_components.nor282.media_player import MAX_BYTES, _convert, _pack

        wav, _ = _pack(bytes(8820))
        # A valid unknown RIFF chunk before data must not reach the instrument.
        with_meta = (
            wav[:4]
            + (len(wav) + 4).to_bytes(4, "little")
            + wav[8:36]
            + b"JUNK\x04\x00\x00\x00test"
            + wav[36:]
        )
        converted, duration = _convert("not-used", with_meta)
        self.assertEqual(converted, wav)
        self.assertAlmostEqual(duration, 0.1)
        with self.assertRaises(ServiceValidationError):
            _convert("not-used", bytes(MAX_BYTES + 1))

    async def test_discovered_profile(self):
        self.device["AccessMode"] = "CHANNEL"
        result = await self.begin({"profile": "channel"})
        result = await self.flow.async_configure(result["flow_id"], {"host": HOST})
        await self.hass.async_block_till_done()
        entry = result["result"]
        self.addAsyncCleanup(self.hass.config_entries.async_unload, entry.entry_id)
        self.assertEqual(entry.data["profile"], "channel")
        coord = entry.runtime_data
        await coord.async_command()
        self.assertIs(coord.data.mains, True)
        self.assertEqual(coord.data.battery, 99)
        self.client.assert_called_once_with(HOST, port=28200, mode="CHANNEL", timeout=3.0)
        await coord.async_release()
        self.assertIsNone(coord.data.mains)
        self.connection.set_mute.assert_not_called()
