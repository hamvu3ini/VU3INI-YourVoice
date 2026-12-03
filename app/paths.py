"""Where everything lives, installed or in a source checkout.

Installed layout (per-user, writable, created by the Inno Setup installer):

    {app}\\app\\            this package
    {app}\\assets\\         logo, icon, help pages, credits
    {app}\\runtime\\        bundled CPython 3.11 + every wheel (torch CUDA, ...)
    {app}\\voicestudio\\    pinned upstream source + built web UI (frontend/dist)
    {app}\\ffmpeg\\         ffmpeg.exe / ffprobe.exe
    {app}\\models\\         Hugging Face cache with the bundled model weights

User state:
    %APPDATA%\\VU3INI_YourVoice\\config.json          settings (roaming)
    %LOCALAPPDATA%\\VU3INI_YourVoice\\data\\           voices, projects, outputs
    %LOCALAPPDATA%\\VU3INI_YourVoice\\logs\\           shell + engine logs

Every root can be overridden by environment variable, which the tests use.
"""
from __future__ import annotations

import os
from pathlib import Path

from .version import APP_ID

APP_ROOT = Path(__file__).resolve().parent.parent


def payload_root() -> Path:
    """Folder holding runtime/, voicestudio/, ffmpeg/ and models/."""
    override = os.environ.get("VU3INI_PAYLOAD")
    if override:
        return Path(override)
    if (APP_ROOT / "voicestudio").is_dir():
        return APP_ROOT  # installed
    return APP_ROOT / "build" / "payload"  # source checkout after build_release


def assets_dir() -> Path:
    return APP_ROOT / "assets"


def asset(name: str) -> Path:
    return assets_dir() / name


def _env_dir(var: str, default_base: str) -> Path:
    override = os.environ.get(var)
    if override:
        return Path(override)
    base = os.environ.get(default_base) or str(Path.home())
    return Path(base) / APP_ID


def appdata_dir() -> Path:
    """Roaming settings folder: %APPDATA%\\VU3INI_YourVoice."""
    return _env_dir("VU3INI_APPDATA", "APPDATA")


def localdata_dir() -> Path:
    """Machine-local bulky state: %LOCALAPPDATA%\\VU3INI_YourVoice."""
    return _env_dir("VU3INI_LOCALDATA", "LOCALAPPDATA")


def config_path() -> Path:
    return appdata_dir() / "config.json"


def logs_dir() -> Path:
    return localdata_dir() / "logs"


def default_data_dir() -> Path:
    return localdata_dir() / "data"


def default_output_dir() -> Path:
    return Path.home() / "Documents" / "VU3INI YourVoice"


def runtime_python(windowed: bool = False) -> Path:
    exe = "pythonw.exe" if windowed else "python.exe"
    return payload_root() / "runtime" / exe


def upstream_dir() -> Path:
    return payload_root() / "voicestudio"


def upstream_backend_dir() -> Path:
    return upstream_dir() / "backend"


def frontend_dist() -> Path:
    return upstream_dir() / "frontend" / "dist"


def ffmpeg_dir() -> Path:
    return payload_root() / "ffmpeg"


def bundled_models_dir() -> Path:
    return payload_root() / "models"


def ensure_user_dirs() -> None:
    for d in (appdata_dir(), localdata_dir(), logs_dir(), default_data_dir()):
        d.mkdir(parents=True, exist_ok=True)
