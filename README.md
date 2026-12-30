# Nor282 for Home Assistant

> This is an independently maintained Home Assistant integration for the Norsonic Nor282. It is not an official Norsonic product and is not supported by Norsonic AS.

Developed and maintained by [Erlend Fasting (@erlenfas)](https://github.com/erlenfas).

**Alpha 2 (0.1.0a2)** is for testing on Home Assistant 2026.12.0 or newer.
Start with power monitoring. Test audio controls only when you can supervise
the amplifier. Playback can unmute the output.

Monitor your Nor282 over the local network. The default profile provides
read-only access to battery level and mains status. You can also enable
generator controls or use the instrument for WAV playback and Home Assistant
text-to-speech.

<p align="center">
  <img src="custom_components/nor282/brand/icon@2x.png" width="240" alt="Nor282 power amplifier viewed from the front and side">
</p>

## Choose a profile

| Profile | Audio source on the Nor282 | What Home Assistant provides |
| --- | --- | --- |
| Power monitoring (default) | Off or any non-WiFi source | Battery percentage and mains power every 30 seconds |
| Generator controls | Off or any non-WiFi source | Power monitoring, mute, level, source, EQ preset, sine frequency, center band and noise bandwidth |
| WAV playback and TTS | WiFi | Media player, volume, mute, stop and power readings during a session |

Both monitoring and generator controls show the power status reported by
the instrument. The mains indication can differ from the physical connection.

The WiFi audio source is separate from the network connection. To switch
between generator controls and playback, change the audio source on the
instrument and choose **Reconfigure** in Home Assistant.

## Install or upgrade

1. Install the integration from **Settings → Marketplace → Add from link**
   using `https://github.com/erlenfas/norsonic-nor282-homeassistant`.
   To choose a published alpha, use **Install another version** in the
   repository menu. Select **Include pre-releases** for future test updates.
   For a manual installation, extract the versioned `nor282-local-*.zip`
   from the [GitHub releases](https://github.com/erlenfas/norsonic-nor282-homeassistant/releases) into the Home
   Assistant configuration directory. Replace the previous
   `custom_components/nor282` folder. On Home Assistant OS the manifest
   should be at `/config/custom_components/nor282/manifest.json`.
2. Restart Home Assistant. For an existing device, use **Reconfigure** to opt
   into controls. Otherwise open **Settings → Devices & services → Add
   integration** and search for **Nor282 (Community)**.
3. Choose the appropriate audio source and profile. Enter an IPv4 address or
   leave the address blank to search the LAN. Repeat for other instruments.
   Home Assistant identifies each instrument by its serial number and
   remembers its last known address.

Home Assistant installs [norsonic-nor282 0.1.1](https://pypi.org/project/norsonic-nor282/0.1.1/)
from PyPI when it first loads the integration. Allow internet access for that
download. Device communication stays local. When upgrading from a bundled
ZIP, replace the whole integration folder so the old `_client` directory
is removed. To install from source, copy `custom_components/nor282` directly
into your configuration directory and restart Home Assistant.

## Connections and availability

Discovery uses UDP port 8500. The integration tries the last known IP address
first. If the address is unreachable or another instrument answers, it broadcasts
on the local network and looks for the saved serial number. It saves the new
address without changing the device, entities or automations.

If broadcasts cannot reach the instrument, for example across VLANs, use
**Reconfigure** to enter its new IPv4 address. The serial number must match.
After a connection drops, the next idle poll can find the instrument again.

The Python client connects to the advertised TCP control port (default 28200)
and handles WAV transfers. The Nor282 accepts only one controller.
The integration checks the serial number, mode and reported connections
before login and verifies the serial again before sending controls.

Monitoring and generator controls use short connections for idle polls.
Both control profiles add **Connect**, **Release session** and a **Control session**
diagnostic. A command opens the session automatically. The integration
serializes commands and sends a keep-alive each second while connected.
The client handles keep-alives during uploads. An idle session closes 60
seconds after the last interaction. Background polls do not extend this
timer. Playback holds the connection until the clip ends or is stopped.

- A generated signal can continue after a disconnect. **Mute or select Off before
  releasing control** to stop the signal.
- Disconnecting during playback stops and mutes the output, resets active
  EQ bands and can erase temporary WAVs. Idle playback mode uses UDP discovery only.
  Battery and mains are unknown until connected. Use **Connect** for a reading.
- After a successful poll, a missed discovery reply or a network error during
  an idle read triggers one fresh attempt. If that fails, entities become
  **unavailable** until a poll succeeds. A reported **off** reading is shown
  immediately. The integration never retries a write or resumes playback
  automatically. Release the session before reconfiguring. Disable
  the integration if another controller needs exclusive access.

## Generator controls

**Mute on means silent.** Select mute before changing a live source, preset
or level. The level is relative gain in dB. Zero is unity gain. The lowest
setting means silence. Home Assistant shows the level the instrument applies.
The API can report Line input but cannot select it.
Changing EQ presets loads the saved preset and may discard unsaved edits.

Choose Sine to enable 20–20000 Hz and band selection. A direct frequency
has no selected band. BandLimited enables the center and bandwidth controls.
Switching to octave width selects the nearest supported center.
The `nor282.set_signal` action sends the source and its parameters in one
command without changing level or mute. Target the device's mute switch.
Replace example entity IDs throughout this guide with yours.

```yaml
action: nor282.set_signal
target:
  entity_id: switch.nor282_282001_mute
data:
  source: BandLimited
  band: 17
  octave_band_fraction: 3
```

Source names are `Off`, `WhiteNoise`, `PinkNoise`, `BrownNoise`, `STIPANoise`,
`Sine` and `BandLimited`. Sine accepts either `frequency` in Hz or `band`.
BandLimited requires `band` and `octave_band_fraction`. Third-octave indices
run from 0 (20 Hz) to 30 (20 kHz), with 17 at 1 kHz. For octave width use
fraction 1 and indices 2, 5, 8, 11, 14, 17, 20, 23, 26 or 29.

## Speech and local WAV files

**Playing a clip can unmute the amplifier.** The media player starts at
−40 dB on each Home Assistant load. Check the connected equipment and choose
a suitable volume before playing. The slider maps 0–100% to −72–0 dB.
Idle volume and mute settings apply to the next clip. A muted player stays
muted. Stop interrupts a clip. A new announcement replaces the current clip.

Set up a [Home Assistant TTS provider](https://www.home-assistant.io/integrations/tts/#preferred-audio-settings).
The integration consumes its audio directly. No separate TTS server or
public media URL is needed. These preferred settings are optional.

```yaml
action: tts.speak
target:
  entity_id: tts.piper
data:
  media_player_entity_id: media_player.nor282_282001_playback
  message: "The sound test will begin in ten seconds."
  options:
    preferred_format: wav
    preferred_sample_rate: 44100
    preferred_sample_channels: 1
    preferred_sample_bytes: 2
```

For files, use the Home Assistant media browser or a local media source.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.nor282_282001_playback
data:
  media_content_type: music
  media_content_id: media-source://media_source/local/announcement.wav
```

Only Home Assistant TTS and WAVs inside configured media directories are
accepted. The integration strips metadata, uses FFmpeg when conversion is
needed and uploads a single temporary `ha.wav` as 44.1 kHz mono 16-bit PCM.
The integration limits input and converted files to 20 MiB each, about
3 min 58 s of converted audio. Upload completes before playback begins. Home Assistant
estimates the end of playback from the clip duration, then mutes the output,
stops playback and disconnects.
There is no streaming, pause or resume.

## Alpha feedback

Please [report issues](https://github.com/erlenfas/norsonic-nor282-homeassistant/issues)
with your Home Assistant version, integration version, selected profile,
steps to reproduce, and what you expected and observed. Remove IP addresses,
serial numbers and credentials from any logs or screenshots before posting.

## Development

Use Python 3.14.2 or newer in the 3.14 series and install FFmpeg on PATH.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python scripts/build_release.py
```

Tests run Home Assistant Core 2026.12.3 with temporary configuration,
simulated device responses, a synthetic TTS provider and silent audio.
They do not operate an instrument. The build command writes a manual
installer to `dist/`. Marketplace installs the integration from the
repository. See the [release checklist](RELEASE.md) for automated checks,
hardware tests and draft releases.

## License and credits

Integration code © 2026 Erlend Fasting, released under the [MIT License](LICENSE).
The following are excluded from that license.

- Product photo © Norsonic AS. Reproduced with permission in both icon sizes.
  Source: [Nor282 product page](https://www.norsonic.com/products/nor282-power-amplifier).
- The separately installed [norsonic-nor282 Python client](https://pypi.org/project/norsonic-nor282/0.1.1/)
  is distributed under the Norsonic Nor282 Python API License.

The [distribution notice](custom_components/nor282/NOTICE) accompanies the integration.
