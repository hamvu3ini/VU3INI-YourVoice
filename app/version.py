"""Single source of version and identity strings.

The version comes from the repository's VERSION file (copied next to the app
at build time); build metadata comes from app/build_info.json, which the
release build writes.
"""
from __future__ import annotations

import json
from pathlib import Path

_HERE = Path(__file__).resolve().parent

APP_NAME = "VU3INI YourVoice"
APP_ID = "VU3INI_YourVoice"
AUTHOR = "Sasanka Boruah"
CALLSIGN = "VU3INI"
AUTHOR_CREDIT = "By Sasanka Boruah -VU3INI"  # exact footer text required on every screen
SPLASH_CREDIT = "Sasanka Boruah — VU3INI"
CONTACT_EMAIL = "hamvu3ini@gmail.com"
UPSTREAM_NAME = "VoiceStudio"
UPSTREAM_URL = "https://github.com/debpalash/VoiceStudio"


def _read_version() -> str:
    for candidate in (_HERE.parent / "VERSION", _HERE / "VERSION"):
        try:
            text = candidate.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if text:
            return text
    return "0.0.0-dev"


def build_info() -> dict:
    """Build date, upstream commit and bundled versions (empty in dev runs)."""
    try:
        return json.loads((_HERE / "build_info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


__version__ = _read_version()
