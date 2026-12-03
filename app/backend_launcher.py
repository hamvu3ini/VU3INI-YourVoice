"""Entry point of the VoiceStudio engine process.

Started by BackendSupervisor as:  runtime\\python.exe -m app.backend_launcher
It (1) installs the offline guard before any upstream import, (2) exits when
the desktop shell dies so no engine is ever orphaned, then (3) runs the
pinned upstream `backend/main.py` exactly as VoiceStudio itself would.
"""
from __future__ import annotations

import json
import os
import runpy
import sys
import threading
from pathlib import Path


def _watch_parent(pid: int) -> None:
    """Block until the shell process exits, then take the engine tree down."""
    if os.name == "nt":
        import ctypes  # noqa: PLC0415

        SYNCHRONIZE = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return
        ctypes.windll.kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
    else:
        import time  # noqa: PLC0415

        while True:
            try:
                os.kill(pid, 0)
            except OSError:
                break
            time.sleep(2)
    try:
        import psutil  # noqa: PLC0415

        for child in psutil.Process().children(recursive=True):
            child.kill()
    except Exception:
        pass
    os._exit(0)


#: VoiceStudio prefs.json key -> bundled HF repo to use when the user has not chosen one.
BUNDLED_PREF_DEFAULTS = {
    # faster-whisper / WhisperX (CTranslate2). Upstream's default is the 2.9 GB
    # Systran large-v3, which is not bundled; the catalogue's curated CUDA/CPU
    # pick, large-v3 Turbo CT2, is.
    "asr_model_faster": "deepdml/faster-whisper-large-v3-turbo-ct2",
}


#: Engines that read their model only from an environment variable (no UI setting).
BUNDLED_ENV_DEFAULTS = {
    # Upstream default "large-v3" resolves to the unbundled Systran repo.
    "ASR_MODEL_WHISPERX": "deepdml/faster-whisper-large-v3-turbo-ct2",
}


def seed_env(env: dict, hub: Path, defaults: dict | None = None) -> list[str]:
    """Set env model pins to bundled repos, unless already set or not bundled."""
    defaults = BUNDLED_ENV_DEFAULTS if defaults is None else defaults
    added = [k for k, repo in defaults.items() if not env.get(k) and _hub_has(hub, repo)]
    for k in added:
        env[k] = defaults[k]
    return added


def _hub_has(hub: Path, repo_id: str) -> bool:
    snaps = hub / ("models--" + repo_id.replace("/", "--")) / "snapshots"
    return snaps.is_dir() and any(p.is_dir() and any(p.iterdir()) for p in snaps.iterdir())


def seed_prefs(data_dir: Path, hub: Path, defaults: dict | None = None) -> list[str]:
    """Point VoiceStudio at bundled models for keys the user has never set.

    Only adds missing keys, never overwrites a choice, and leaves an unreadable
    prefs.json alone. Returns the keys written.
    """
    defaults = BUNDLED_PREF_DEFAULTS if defaults is None else defaults
    path = data_dir / "prefs.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict):
        return []
    added = [k for k, repo in defaults.items()
             if k not in data and not os.environ.get(k.upper()) and _hub_has(hub, repo)]
    if not added:
        return []
    for k in added:
        data[k] = defaults[k]
    data_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.vu3ini-tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return added


def main() -> None:
    data_dir, hub = os.environ.get("OMNIVOICE_DATA_DIR"), os.environ.get("HF_HUB_CACHE")
    if data_dir and hub:
        try:
            for key in seed_prefs(Path(data_dir), Path(hub)) + seed_env(os.environ, Path(hub)):
                print(f"[vu3ini] preselected bundled model for {key}", flush=True)
        except OSError as exc:
            print(f"[vu3ini] could not preselect bundled models: {exc}", flush=True)

    if os.environ.get("VU3INI_OFFLINE_STRICT") == "1":
        from app import netguard  # noqa: PLC0415

        netguard.install()

    parent = os.environ.get("VU3INI_PARENT_PID")
    if parent and parent.isdigit():
        threading.Thread(target=_watch_parent, args=(int(parent),), daemon=True, name="vu3ini-parent").start()

    backend_dir = Path(os.environ["VU3INI_BACKEND_DIR"]).resolve()
    upstream_root = backend_dir.parent
    sys.path[:0] = [str(backend_dir), str(upstream_root)]
    os.chdir(backend_dir)
    sys.argv = [str(backend_dir / "main.py")]
    runpy.run_path(str(backend_dir / "main.py"), run_name="__main__")


if __name__ == "__main__":
    main()
