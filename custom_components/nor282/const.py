"""Constants for the Nor282 community integration."""

from datetime import timedelta

DOMAIN = "nor282"
UPDATE_INTERVAL = timedelta(seconds=30)

PROFILE = "profile"
MONITOR = "monitor"
REMOTE = "remote"
CHANNEL = "channel"
PROFILES = {
    MONITOR: "Power monitoring",
    REMOTE: "Generator controls",
    CHANNEL: "WAV playback and TTS",
}
SOURCES = ["Off", "WhiteNoise", "PinkNoise", "BrownNoise", "BandLimited", "Sine", "STIPANoise"]
PRESETS = [
    "Flat",
    "Nor276_8dB",
    "Nor276_6dB",
    "Nor276_4dB",
    "Nor275_8dB",
    "Nor283_Max",
    "Nor283_6dB",
    "Nor283_3dB",
    "User1",
    "User2",
    "User3",
]
BANDS = "20 25 31.5 40 50 63 80 100 125 160 200 250 315 400 500 630 800 1000 1250 1600 2000 2500 3150 4000 5000 6300 8000 10000 12500 16000 20000".split()
OCTAVES = BANDS[2::3]
