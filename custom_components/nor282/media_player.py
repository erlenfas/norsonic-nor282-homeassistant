"""One-shot Nor282 playback of Home Assistant speech and local WAVs."""

import asyncio
import subprocess
import wave
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from homeassistant.components import media_source
from homeassistant.components.media_player import MediaPlayerEntity, MediaPlayerState
from homeassistant.components.media_player import MediaPlayerEntityFeature as Feature
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .coordinator import stop_audio
from .entity import Nor282Entity

PARALLEL_UPDATES = 0
LOCAL = "media-source://media_source/"
MAX_BYTES = 20 * 1024 * 1024
RATE = 44100
FILENAME = "ha.wav"


def _local_wav(root, name):
    directory = Path(root).resolve()
    path = (directory / name).resolve()
    if not path.is_relative_to(directory) or path.suffix.lower() != ".wav" or not path.is_file():
        raise ServiceValidationError("Choose a WAV file in a configured media directory")
    with path.open("rb") as file:
        return file.read(MAX_BYTES + 1)


def _convert(binary, audio):
    """Produce a canonical 44-byte PCM header, even for streamed provider audio."""
    if not 0 < len(audio) <= MAX_BYTES:
        raise ServiceValidationError("Expected nonempty audio of at most 20 MiB")
    # Home Assistant can already deliver the right PCM encoding. Extract frames
    # and rebuild the header to remove metadata without transcoding a second time.
    if audio.startswith(b"RIFF"):
        try:
            with wave.open(BytesIO(audio), "rb") as source:
                if source.getparams()[:3] == (1, 2, RATE):
                    return _pack(source.readframes(source.getnframes()))
        except wave.Error, EOFError:
            pass
    try:
        pcm = subprocess.run(
            [
                binary,
                "-nostdin",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "pipe",
                "-i",
                "pipe:0",
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(RATE),
                "-t",
                "238",
                "-f",
                "s16le",
                "pipe:1",
            ],
            input=audio,
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError) as err:
        raise HomeAssistantError(
            "Could not convert audio. Check FFmpeg and the input file"
        ) from err
    return _pack(pcm)


def _pack(pcm):
    if not pcm or len(pcm) % 2 or len(pcm) + 44 > MAX_BYTES:
        raise ServiceValidationError("Converted audio must be nonempty and fit in 20 MiB")
    stream = BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return stream.getvalue(), len(pcm) / (2 * RATE)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Player(entry.runtime_data, "player")])


class Player(Nor282Entity, MediaPlayerEntity):
    """Keep playback settings in memory, starting quietly on each HA load."""

    _attr_supported_features = (
        Feature.PLAY_MEDIA
        | Feature.STOP
        | Feature.BROWSE_MEDIA
        | Feature.VOLUME_SET
        | Feature.VOLUME_MUTE
    )
    _level = -40
    _muted = False

    @property
    def state(self):
        return MediaPlayerState.PLAYING if self.media_duration else MediaPlayerState.IDLE

    @property
    def media_duration(self):
        return self.coordinator.data.duration

    @property
    def volume_level(self):
        return (self._level + 72) / 72

    @property
    def is_volume_muted(self):
        return self._muted

    async def async_set_volume_level(self, volume):
        level = round(volume * 72) - 72
        await self.coordinator.async_command(lambda c: c.set_level(level), playing_only=True)
        self._level = level
        self.async_write_ha_state()

    async def async_mute_volume(self, mute):
        await self.coordinator.async_command(lambda c: c.set_mute(mute), playing_only=True)
        self._muted = mute
        self.async_write_ha_state()

    async def async_browse_media(self, media_content_type=None, media_content_id=None):
        return await media_source.async_browse_media(
            self.hass,
            media_content_id or LOCAL.rstrip("/"),
            content_filter=lambda item: item.media_content_id.lower().endswith(".wav"),
        )

    async def _audio(self, media_id):
        if media_id.startswith("media-source://tts/"):
            if "tts" not in self.hass.config.components:
                raise ServiceValidationError("Set up a Home Assistant TTS provider first")
            from homeassistant.components import tts

            try:
                async with asyncio.timeout(60):
                    _, audio = await tts.async_get_media_source_audio(self.hass, media_id)
                    return audio
            except (ValueError, TimeoutError) as err:
                raise HomeAssistantError("Unable to obtain speech from Home Assistant") from err
        if media_id.startswith(LOCAL):
            directory, _, name = media_id[len(LOCAL) :].partition("/")
            if directory in self.hass.config.media_dirs:
                try:
                    return await self.hass.async_add_executor_job(
                        _local_wav, self.hass.config.media_dirs[directory], name
                    )
                except (OSError, ValueError) as err:
                    raise HomeAssistantError("Unable to read local WAV") from err
        raise ServiceValidationError("Choose Home Assistant TTS or a local media-source WAV")

    async def async_play_media(self, media_type, media_id, **kwargs):
        cancelled = self.coordinator.begin_playback()
        audio = await self._audio(media_id)
        binary = "ffmpeg"
        if "ffmpeg" in self.hass.config.components:
            from homeassistant.components.ffmpeg import get_ffmpeg_manager

            binary = get_ffmpeg_manager(self.hass).binary
        wav, duration = await self.hass.async_add_executor_job(_convert, binary, audio)
        if cancelled.is_set():
            return
        level, muted = self._level, self._muted

        def play(client):
            if cancelled.is_set():
                return
            stop_audio(client)
            with NamedTemporaryFile(suffix=".wav") as file:
                file.write(wav)
                file.flush()
                client.upload_playback_file(file.name, FILENAME)
            if cancelled.is_set():
                return
            client.set_level(level)
            client.start_playback(FILENAME)
            if not muted and not cancelled.is_set():
                client.set_mute(False)

        await self.coordinator.async_command(play, duration=duration, cancelled=cancelled)

    async def async_media_stop(self):
        await self.coordinator.async_release()
