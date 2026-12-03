"""Pre-packaging verification. Exit code 0 only when every check passes.

    python scripts/verify_before_zip.py payload   --build-dir C:\\VU3INI_build [--deep]
    python scripts/verify_before_zip.py installer --dist dist
    python scripts/verify_before_zip.py zip       --dist dist

payload   : runtime imports (torch CUDA build, PySide6, FastAPI…), dependency
            consistency, installed-file hashes against every package's RECORD
            (--deep), upstream source + licence + web UI, FFmpeg, model hashes,
            app files, branding assets and credits.
installer : the compiled setup .exe (and disk-spanning .bin slices) exists,
            carries the VERSION number, and is not truncated.
zip       : the release archive opens, every CRC is valid, and it contains the
            setup files. A JSON report is written next to the artefacts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQUIRED_ASSETS = ["logo.png", "logo_round.png", "app.ico", "credits.json"]
REQUIRED_APP = ["__main__.py", "backend_launcher.py", "splash.py", "main_window.py", "compute.py", "config.py"]
RUNTIME_IMPORTS = ["torch", "torchaudio", "PySide6.QtWebEngineWidgets", "fastapi", "uvicorn", "transformers",
                   "huggingface_hub", "psutil", "pynvml", "docx", "soundfile", "numpy"]
CREATE_NO_WINDOW = 0x08000000


def version() -> str:
    return (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def setup_name(ver: str | None = None) -> str:
    return f"VU3INI_YourVoice_Setup_v{ver or version()}.exe"


def zip_name(ver: str | None = None) -> str:
    return f"VU3INI_YourVoice_Installer_v{ver or version()}.zip"


@dataclass
class Report:
    stage: str
    passed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def check(self, ok: bool, label: str, detail: str = "") -> bool:
        (self.passed if ok else self.failed).append(label + (f" — {detail}" if detail else ""))
        print(("  [ OK ] " if ok else "  [FAIL] ") + label + (f" — {detail}" if detail else ""), flush=True)
        return ok

    @property
    def ok(self) -> bool:
        return not self.failed

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"verification_{self.stage}.json").write_text(
            json.dumps({"stage": self.stage, "version": version(), "ok": self.ok,
                        "passed": self.passed, "failed": self.failed}, indent=1), encoding="utf-8")


def _run(cmd: list, timeout: int = 900) -> tuple[int, str]:
    try:
        r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace",
                           creationflags=CREATE_NO_WINDOW if sys.platform == "win32" else 0)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


RECORD_CHECK = r"""
import base64, hashlib, importlib.metadata as md, sys, os
bad, checked = [], 0
for d in md.distributions():
    for f in d.files or []:
        if not f.hash or f.hash.mode != 'sha256':
            continue
        if str(f).startswith('../../Scripts/'):
            continue  # console-script launchers: not library code, the app never runs them
        if d.metadata['Name'] == 'pip' and str(f).startswith('pip/_vendor/distlib/') and str(f).endswith('.exe'):
            continue  # python-build-standalone ships its own patched pip launcher stubs
        if str(f).startswith('tests/'):
            continue  # stray top-level test folders that several wheels install over each other
        p = d.locate_file(f)
        try:
            data = open(p, 'rb').read()
        except OSError:
            bad.append(f'{d.metadata["Name"]}: missing {f}'); continue
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()
        checked += 1
        if digest != f.hash.value:
            bad.append(f'{d.metadata["Name"]}: modified {f}')
print(checked)
for b in bad[:50]: print(b)
sys.exit(1 if bad else 0)
"""


def verify_payload(payload: Path, deep: bool = False) -> Report:
    rep = Report("payload")
    py = payload / "runtime" / "python.exe"
    if rep.check(py.exists(), "Bundled Python runtime", str(py)):
        code, out = _run([py, "-I", "-c", "import sys; print(sys.version.split()[0])"])
        rep.check(code == 0 and out.startswith("3.11"), "Runtime is CPython 3.11", out)
        for mod in RUNTIME_IMPORTS:
            code, out = _run([py, "-I", "-c", f"import {mod}"], timeout=300)
            rep.check(code == 0, f"import {mod}", out.splitlines()[-1] if code else "")
        code, out = _run([py, "-I", "-c", "import torch; print(torch.__version__, torch.version.cuda)"])
        rep.check(code == 0 and "None" not in out, "PyTorch is a CUDA build (also runs on CPU)", out)
        code, out = _run([py, "-I", "-m", "pip", "check"])
        if "No module named pip" in out:
            code, out = _run(["uv", "pip", "check", "--python", py])
        rep.check(code == 0, "Bundled packages are mutually consistent", out.splitlines()[-1] if out else "")
        if deep:
            code, out = _run([py, "-I", "-c", RECORD_CHECK], timeout=3600)
            lines = out.splitlines()
            rep.check(code == 0, "Every installed wheel file matches its RECORD hash",
                      f"{lines[0] if lines else 0} files" + ("; " + "; ".join(lines[1:4]) if code else ""))
    up = payload / "voicestudio"
    rep.check((up / "backend" / "main.py").exists(), "VoiceStudio engine source")
    rep.check((up / "LICENSE").exists(), "VoiceStudio AGPL-3.0 licence (corresponding source shipped)")
    rep.check((up / "frontend" / "dist" / "index.html").exists(), "VoiceStudio web UI build")
    for exe in ("ffmpeg.exe", "ffprobe.exe"):
        f = payload / "ffmpeg" / exe
        ok = f.exists() and _run([f, "-version"], timeout=60)[0] == 0
        rep.check(ok, f"FFmpeg: {exe} runs")
    mdir = payload / "models"
    if rep.check((mdir / "manifest.json").exists(), "Model manifest present"):
        sys.path.insert(0, str(ROOT))
        from app.models import verify_bundled  # noqa: PLC0415

        r = verify_bundled(mdir)
        rep.check(r.passed, "Bundled model files match their SHA-256", r.summary())
    cudnn8 = payload / "runtime" / "Lib" / "site-packages" / "cudnn8_compat" / "nvidia" / "cudnn" / "bin"
    n_cudnn8 = len(list(cudnn8.glob("cudnn*64_8.dll"))) if cudnn8.is_dir() else 0
    rep.check(n_cudnn8 >= 7, "cuDNN 8 side-load for faster-whisper / WhisperX", f"{n_cudnn8} DLLs")
    for f in REQUIRED_APP:
        rep.check((payload / "app" / f).exists(), f"app/{f}")
    for f in REQUIRED_ASSETS:
        rep.check((payload / "assets" / f).exists(), f"assets/{f}")
    rep.check(len(list((payload / "assets" / "help").glob("*.md"))) >= 5, "Help pages")
    for f in ("VERSION", "LICENSE"):
        rep.check((payload / f).exists(), f)
    if (payload / "VERSION").exists():
        rep.check((payload / "VERSION").read_text(encoding="utf-8").strip() == version(), "Payload VERSION matches")
    info = payload / "app" / "build_info.json"
    rep.check(info.exists(), "Build info written")
    return rep


def verify_installer(dist: Path, min_total_bytes: int = 1_000_000_000) -> Report:
    rep = Report("installer")
    exe = dist / setup_name()
    if rep.check(exe.exists(), f"Setup program {exe.name}"):
        size = exe.stat().st_size
        rep.check(size > 100_000, "Setup program is not truncated", f"{size / 2**20:.1f} MB")
        rep.check(exe.read_bytes()[:2] == b"MZ", "Setup program is a Windows executable")
    slices = sorted(dist.glob(f"{exe.stem}-*.bin"))
    total = sum(p.stat().st_size for p in slices) + (exe.stat().st_size if exe.exists() else 0)
    rep.check(total >= min_total_bytes, "Installer carries the full offline payload",
              f"{len(slices)} data slices, {total / 2**30:.2f} GB in total")
    biggest = max((p.stat().st_size for p in slices), default=0)
    rep.check(biggest < 2**31, "Every file is under 2 GiB (GitHub release assets, FAT32)",
              f"largest slice {biggest / 2**30:.2f} GiB")
    return rep


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(8 * 2**20):
            h.update(chunk)
    return h.hexdigest()


def verify_zip(dist: Path) -> Report:
    rep = Report("zip")
    z = dist / zip_name()
    if not rep.check(z.exists(), f"Release archive {z.name}"):
        return rep
    try:
        with zipfile.ZipFile(z) as zf:
            bad = zf.testzip()
            names = zf.namelist()
        rep.check(bad is None, "All CRCs valid", bad or "")
        rep.check(any(n.endswith(setup_name()) for n in names), "Archive contains the setup program")
        rep.check(any(n.endswith("README.txt") for n in names), "Archive contains install instructions")
    except zipfile.BadZipFile as exc:
        rep.check(False, "Archive opens", str(exc))
    digest = sha256(z)
    (dist / (z.name + ".sha256")).write_text(f"{digest}  {z.name}\n", encoding="utf-8")
    rep.check(True, "SHA-256 written", digest)
    return rep


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["payload", "installer", "zip"])
    ap.add_argument("--build-dir", default=str(ROOT / "build"))
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    ap.add_argument("--deep", action="store_true", help="also re-hash every installed package file")
    args = ap.parse_args(argv)
    print(f"Verifying {args.stage} for v{version()}")
    if args.stage == "payload":
        rep = verify_payload(Path(args.build_dir) / "payload", args.deep)
        rep.save(Path(args.build_dir))
    elif args.stage == "installer":
        rep = verify_installer(Path(args.dist))
        rep.save(Path(args.dist))
    else:
        rep = verify_zip(Path(args.dist))
        rep.save(Path(args.dist))
    print(f"\n{len(rep.passed)} passed, {len(rep.failed)} failed")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
