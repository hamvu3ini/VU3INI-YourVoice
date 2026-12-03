"""Assemble the complete offline payload that the installer ships.

    python scripts/vendor.py --build-dir C:\\VU3INI_build

Produces <build-dir>\\payload with:
    runtime\\        CPython 3.11 (python-build-standalone, relocatable) with every
                    package from VoiceStudio's uv.lock (PyTorch CUDA 12.8 build, which
                    also runs on CPU-only PCs) plus the shell's own packages
    voicestudio\\    upstream source at the pinned commit + built web UI (frontend\\dist)
    ffmpeg\\         ffmpeg.exe / ffprobe.exe (VoiceStudio's pinned, SHA-256-checked build)
    models\\hub\\    Hugging Face cache with the default speech + transcription models
    models\\manifest.json   SHA-256 of every bundled weight file
    app\\, assets\\ (incl. credits.json), VERSION, LICENSE, README.md, UPSTREAM_REF

Needs: git, uv, bun (to build VoiceStudio's web UI) and internet access.
Every step is skipped when its output already exists, so a failed build resumes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPSTREAM_GIT = "https://github.com/debpalash/VoiceStudio.git"
PYTHON_VERSION = "3.11"
TORCH_INDEX = "https://download.pytorch.org/whl/cu128"
DEFAULT_MODELS = [
    "k2-fsa/OmniVoice",                           # text-to-speech
    "openai/whisper-large-v3-turbo",              # speech-to-text, PyTorch Whisper
    "deepdml/faster-whisper-large-v3-turbo-ct2",  # same model for faster-whisper / WhisperX (needs cuDNN 8)
    "csukuangfj/sherpa-onnx-whisper-tiny",        # live dictation
]
SHELL_REQUIREMENTS = ROOT / "requirements-shell.txt"


def step(msg: str) -> None:
    print(f"\n=== {msg}", flush=True)


def run(cmd: list, cwd: Path | None = None, env: dict | None = None) -> str:
    print("  $", " ".join(str(c) for c in cmd), flush=True)
    res = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, text=True, capture_output=True,
                         encoding="utf-8", errors="replace")
    if res.returncode != 0:
        sys.stdout.write(res.stdout[-4000:])
        sys.stderr.write(res.stderr[-4000:])
        raise SystemExit(f"Command failed ({res.returncode}): {cmd[0]}")
    return res.stdout


def need(tool: str, hint: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise SystemExit(f"'{tool}' not found on PATH. {hint}")
    return path


# --------------------------------------------------------------------- steps
def fetch_upstream(payload: Path, ref: str) -> tuple[Path, list[str], str]:
    src = payload / "voicestudio"
    meta = payload.parent / "upstream_meta.json"
    if (src / "backend" / "main.py").exists() and meta.exists():
        m = json.loads(meta.read_text(encoding="utf-8"))
        return src, m["contributors"], m["version"]
    step(f"Cloning VoiceStudio @ {ref[:12]}")
    if src.exists():
        shutil.rmtree(src)
    run(["git", "-c", "core.longpaths=true", "clone", "--filter=blob:none", "--no-checkout", UPSTREAM_GIT, src])
    run(["git", "-c", "core.longpaths=true", "checkout", "--quiet", ref], cwd=src)
    run(["git", "-c", "core.longpaths=true", "submodule", "update", "--init", "--depth", "1"], cwd=src)
    authors = run(["git", "log", "--format=%an"], cwd=src).splitlines()
    counts: dict[str, int] = {}
    for a in authors:
        if a and not a.endswith("[bot]"):
            counts[a] = counts.get(a, 0) + 1
    contributors = [a for a, _ in sorted(counts.items(), key=lambda kv: -kv[1])]
    version = json.loads((src / "package.json").read_text(encoding="utf-8")).get("version", "")
    meta.write_text(json.dumps({"contributors": contributors, "version": version, "commit": ref}), encoding="utf-8")
    shutil.rmtree(src / ".git", onerror=lambda f, p, e: (os.chmod(p, 0o666), f(p)))
    return src, contributors, version


def build_frontend(src: Path) -> None:
    dist = src / "frontend" / "dist" / "index.html"
    if dist.exists():
        return
    step("Building the VoiceStudio web UI (bun)")
    bun = need("bun", "Install Bun from https://bun.sh (it builds VoiceStudio's web UI).")
    run([bun, "install", "--frozen-lockfile"], cwd=src)
    run([bun, "run", "--cwd", "electron", "build:web"], cwd=src)
    if not dist.exists():
        raise SystemExit("Web UI build finished but frontend/dist/index.html is missing")
    shutil.rmtree(src / "node_modules", ignore_errors=True)
    shutil.rmtree(src / "electron" / "node_modules", ignore_errors=True)


def install_runtime(payload: Path, build: Path) -> Path:
    runtime = payload / "runtime"
    py = runtime / "python.exe"
    if py.exists():
        return py
    step(f"Installing a relocatable CPython {PYTHON_VERSION} (python-build-standalone)")
    uv = need("uv", "Install uv from https://docs.astral.sh/uv/")
    pbs = build / "pbs"
    run([uv, "python", "install", PYTHON_VERSION, "--install-dir", pbs])
    exe = next(p for p in pbs.rglob("python.exe") if "Scripts" not in p.parts)
    shutil.copytree(exe.parent, runtime)
    # Allow pip-style installs into this private interpreter.
    for marker in runtime.rglob("EXTERNALLY-MANAGED"):
        marker.unlink()
    return py


def install_packages(py: Path, src: Path, build: Path) -> None:
    stamp = build / "packages.done"
    if stamp.exists():
        return
    step("Installing VoiceStudio's locked dependencies (CUDA 12.8 PyTorch) into the runtime")
    uv = need("uv", "Install uv from https://docs.astral.sh/uv/")
    lock_reqs = build / "requirements.lock.txt"
    run([uv, "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes",
         "--format", "requirements-txt", "-o", lock_reqs], cwd=src)
    common = [uv, "pip", "install", "--python", py, "--break-system-packages", "--link-mode", "copy",
              "--index-strategy", "unsafe-best-match", "--extra-index-url", TORCH_INDEX]
    run(common + ["-r", lock_reqs], cwd=src)  # lock has ./vendor/wheels paths
    run(common + ["-r", SHELL_REQUIREMENTS])
    run([py, "-c", "import torch, PySide6, fastapi, transformers; print(torch.__version__, torch.version.cuda)"])
    stamp.write_text("ok", encoding="utf-8")


CUDNN8_SPEC = "nvidia-cudnn-cu12==8.9.7.29"


def cudnn8_dir(py: Path) -> Path:
    """Where upstream backend/core/cudnn8.py looks: <sys.prefix>/Lib/site-packages/cudnn8_compat."""
    return py.parent / "Lib" / "site-packages" / "cudnn8_compat"


def install_cudnn8(py: Path) -> None:
    """CTranslate2 (faster-whisper, WhisperX) needs cuDNN 8; PyTorch ships cuDNN 9.

    Mirrors upstream scripts/setup.py: side-load cuDNN 8 into its own folder
    so it never shadows the cuDNN 9 that torch imports.
    """
    target = cudnn8_dir(py)
    if len(list((target / "nvidia" / "cudnn" / "bin").glob("cudnn*64_8.dll"))) >= 5:
        return
    step(f"Side-loading cuDNN 8 for CTranslate2 ({CUDNN8_SPEC})")
    uv = need("uv", "Install uv from https://docs.astral.sh/uv/")
    run([uv, "pip", "install", "--python", py, "--break-system-packages", "--link-mode", "copy",
         "--no-deps", "--target", target, CUDNN8_SPEC])
    dlls = list((target / "nvidia" / "cudnn" / "bin").glob("cudnn*64_8.dll"))
    if len(dlls) < 5:
        raise SystemExit(f"cuDNN 8 side-load incomplete: {len(dlls)} DLLs in {target}")


def fetch_ffmpeg(payload: Path, src: Path, build: Path) -> None:
    dest = payload / "ffmpeg"
    if (dest / "ffmpeg.exe").exists() and (dest / "ffprobe.exe").exists():
        return
    step("Fetching VoiceStudio's pinned FFmpeg build")
    text = (src / "backend" / "services" / "media_tools.py").read_text(encoding="utf-8")
    repo = re.search(r'_FFBIN_REPO = "([^"]+)"', text).group(1)
    commit = re.search(r'_FFBIN_COMMIT = "([0-9a-f]+)"', text).group(1)
    tree = re.search(r'_FFBIN_TREE = "([^"]+)"', text).group(1)
    sha = re.search(r'"win32": \("([0-9a-f]{64})"', text).group(1)
    url = f"https://github.com/{repo}/raw/{commit}/{tree}/win32.zip"
    zpath = build / "ffmpeg_win32.zip"
    if not zpath.exists():
        print("  downloading", url)
        with urllib.request.urlopen(url, timeout=600) as r, open(zpath, "wb") as fh:  # noqa: S310
            shutil.copyfileobj(r, fh)
    digest = hashlib.sha256(zpath.read_bytes()).hexdigest()
    if digest != sha:
        zpath.unlink()
        raise SystemExit(f"FFmpeg checksum mismatch: {digest} != {sha}")
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        for name in z.namelist():
            base = name.rsplit("/", 1)[-1].lower()
            if base in ("ffmpeg.exe", "ffprobe.exe") or base.endswith(".dll"):
                (dest / base).write_bytes(z.read(name))
    if not (dest / "ffmpeg.exe").exists():
        raise SystemExit("ffmpeg.exe not found in the pinned archive")


def fetch_models(py: Path, payload: Path, repos: list[str]) -> None:
    models = payload / "models"
    manifest = models / "manifest.json"

    def present(repo: str) -> bool:
        snaps = models / "hub" / ("models--" + repo.replace("/", "--")) / "snapshots"
        return snaps.is_dir() and any(any(p.iterdir()) for p in snaps.iterdir() if p.is_dir())

    missing = [r for r in repos if not present(r)]
    if manifest.exists() and not missing:
        return
    repos = missing or repos
    step(f"Downloading models into the bundled Hugging Face cache: {', '.join(repos)}")
    code = (
        "import sys; from huggingface_hub import snapshot_download\n"
        "cache = sys.argv[1]\n"
        "for repo in sys.argv[2:]:\n"
        "    print('  ', repo, flush=True); snapshot_download(repo, cache_dir=cache)\n"
    )
    run([py, "-I", "-c", code, models / "hub", *repos])
    sys.path.insert(0, str(ROOT))
    from app.models import write_manifest  # noqa: PLC0415

    data = write_manifest(models)
    print(f"  manifest: {len(data['files'])} files")


def write_credits(py: Path, payload: Path, contributors: list[str]) -> None:
    step("Writing credits.json from bundled package metadata")
    code = (
        "import json, importlib.metadata as md\n"
        "rows = {}\n"
        "for d in md.distributions():\n"
        "    m = d.metadata; n = m.get('Name') or ''\n"
        "    if not n: continue\n"
        "    lic = m.get('License-Expression') or ''\n"
        "    if not lic and (m.get('License') or '').strip():\n"
        "        lic = m.get('License').strip().splitlines()[0][:60]\n"
        "    if not lic:\n"
        "        cls = [c.split('::')[-1].strip() for c in (m.get_all('Classifier') or []) if c.startswith('License ::')]\n"
        "        lic = ', '.join(cls)[:60]\n"
        "    rows[n.lower()] = {'name': n, 'version': d.version, 'license': lic, 'author': (m.get('Author') or m.get('Author-email') or m.get('Maintainer') or '').split('<')[0].strip()[:60]}\n"
        "print(json.dumps(sorted(rows.values(), key=lambda r: r['name'].lower())))\n"
    )
    packages = json.loads(run([py, "-I", "-c", code]))
    out = payload / "assets" / "credits.json"
    out.write_text(json.dumps({"upstream_contributors": contributors, "packages": packages}, indent=1), encoding="utf-8")


def copy_app(payload: Path) -> None:
    step("Copying the VU3INI YourVoice application")
    for d in ("app", "assets"):
        if (payload / d).exists():
            shutil.rmtree(payload / d)
        shutil.copytree(ROOT / d, payload / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "build_info.json", "logo_source.*"))
    for f in ("VERSION", "LICENSE", "README.md", "UPSTREAM_REF", "THIRD_PARTY_NOTICES.md"):
        if (ROOT / f).exists():
            shutil.copy2(ROOT / f, payload / f)


def write_build_info(py: Path, payload: Path, ref: str, upstream_version: str) -> None:
    out = run([py, "-I", "-c", "import torch; print(torch.__version__); print(torch.version.cuda or '')"]).split()
    info = {
        "version": (ROOT / "VERSION").read_text(encoding="utf-8").strip(),
        "build_date": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "upstream_commit": ref,
        "upstream_version": upstream_version,
        "torch": out[0] if out else "",
        "cuda": out[1] if len(out) > 1 else "",
        "python": PYTHON_VERSION,
    }
    (payload / "app" / "build_info.json").write_text(json.dumps(info, indent=1), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build-dir", default=os.environ.get("VU3INI_BUILD_DIR", str(ROOT / "build")))
    ap.add_argument("--ref", default=(ROOT / "UPSTREAM_REF").read_text(encoding="utf-8").strip())
    ap.add_argument("--models", nargs="*", default=DEFAULT_MODELS)
    ap.add_argument("--skip-models", action="store_true")
    args = ap.parse_args()

    need("git", "Install Git for Windows.")
    build = Path(args.build_dir).resolve()
    payload = build / "payload"
    payload.mkdir(parents=True, exist_ok=True)
    if len(str(payload)) > 40:
        print(f"WARNING: build path {payload} is long; Windows DLL loading can fail past 260 characters. "
              "Use a short --build-dir such as C:\\VU3INI_build.")

    src, contributors, upstream_version = fetch_upstream(payload, args.ref)
    build_frontend(src)
    py = install_runtime(payload, build)
    install_packages(py, src, build)
    install_cudnn8(py)
    fetch_ffmpeg(payload, src, build)
    if not args.skip_models:
        fetch_models(py, payload, args.models)
    copy_app(payload)
    write_credits(py, payload, contributors)
    write_build_info(py, payload, args.ref, upstream_version)
    run([py, "-I", "-m", "compileall", "-q", payload / "app"])
    step(f"Payload ready: {payload}")


if __name__ == "__main__":
    main()
