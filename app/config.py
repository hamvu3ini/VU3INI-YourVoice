"""Persistent settings in %APPDATA%\\VU3INI_YourVoice\\config.json.

Values are read and written with dotted keys ("compute.mode"). Unknown keys
in the file are kept; missing keys fall back to DEFAULTS, so an older or
hand-edited file always loads. A corrupt file is moved aside to
config.json.bad and the defaults are used.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from . import paths

log = logging.getLogger(__name__)

COMPUTE_MODES = ("auto", "gpu", "cpu", "hybrid")
PRECISIONS = ("fp16", "bf16", "fp32", "int8")
THEMES = ("light", "dark", "system")
TIMESTAMP_FORMATS = ("HH:MM:SS.mmm", "HH:MM:SS", "MM:SS", "seconds", "disabled")
OUTPUT_FORMATS = ("txt", "srt", "vtt", "json", "docx", "wav", "mp3", "flac")

DEFAULTS: dict[str, Any] = {
    "models": {
        "active_tts": "k2-fsa/OmniVoice",
        "active_asr": "openai/whisper-large-v3-turbo",
        "model_dir": "",  # empty = bundled {app}\models
        "verify_on_start": False,
    },
    "compute": {
        "mode": "auto",
        "gpu_index": 0,
        "cpu_threads": 0,  # 0 = physical cores
        "batch_size": 1,
        "precision": "fp16",
        "auto_cpu_fallback": True,
    },
    "audio": {
        "input_language": "auto",
        "output_language": "en",
        "speakers_mode": "auto",  # auto | fixed
        "min_speakers": 1,
        "max_speakers": 4,
        "sample_rate": 24000,
        "vad_sensitivity": 0.5,
    },
    "output": {
        "formats": ["srt", "txt", "wav"],
        "timestamp_format": "HH:MM:SS.mmm",
        "input_dir": "",
        "output_dir": "",
        "name_template": "{stem}_{date}_{time}",
    },
    "appearance": {
        "theme": "light",
        "ui_font_family": "Segoe UI",
        "ui_font_size": 10,
        "editor_font_family": "Consolas",
        "editor_font_size": 11,
        "always_show_terms": True,
    },
    "network": {
        "offline_strict": True,
        "check_updates": False,
        "allow_model_downloads": False,
        "update_feed_url": "",
    },
    "legal": {"accepted_terms_version": ""},
    "window": {"geometry": ""},
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else paths.config_path()
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self._listeners: list = []
        self.load()

    # ---- persistence -------------------------------------------------
    def load(self) -> None:
        if not self.path.exists():
            self.data = copy.deepcopy(DEFAULTS)
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("config root is not an object")
            self.data = _deep_merge(DEFAULTS, raw)
        except (OSError, ValueError) as exc:
            log.warning("Unreadable config %s (%s); using defaults", self.path, exc)
            try:
                os.replace(self.path, self.path.with_suffix(".json.bad"))
            except OSError:
                pass
            self.data = copy.deepcopy(DEFAULTS)

    def save(self) -> None:
        """Atomic write: temp file in the same folder, then replace."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix="config.", suffix=".tmp", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ---- access ------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, key: str, value: Any, save: bool = True) -> None:
        parts = key.split(".")
        node = self.data
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        old = node.get(parts[-1])
        node[parts[-1]] = value
        if save:
            self.save()
        if old != value:
            for cb in list(self._listeners):
                cb(key, value)

    def on_change(self, callback) -> None:
        self._listeners.append(callback)

    def reset(self, section: str | None = None) -> None:
        if section:
            self.data[section] = copy.deepcopy(DEFAULTS[section])
        else:
            self.data = copy.deepcopy(DEFAULTS)
        self.save()

    # ---- derived -----------------------------------------------------
    def model_dir(self) -> Path:
        custom = self.get("models.model_dir")
        return Path(custom) if custom else paths.bundled_models_dir()

    def output_dir(self) -> Path:
        custom = self.get("output.output_dir")
        return Path(custom) if custom else paths.default_output_dir()
