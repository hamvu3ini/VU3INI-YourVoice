"""Pack the setup program, its data slices and instructions into the release zip.

    python scripts/make_zip.py --dist dist

Uses ZIP64 and stores the already-compressed installer files without
recompressing them, so archives larger than 4 GB work and packing is fast.
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from verify_before_zip import setup_name, version, zip_name  # noqa: E402

README = """VU3INI YourVoice v{ver} — offline installer
By Sasanka Boruah -VU3INI   ·   hamvu3ini@gmail.com

1. Extract this whole archive to one folder (all files must stay together).
2. Double-click {setup}.
3. Follow the setup wizard. Installation needs about 20 GB of free disk space
   and works without an internet connection.
4. Start "VU3INI YourVoice" from the Start Menu or the desktop shortcut.

Windows 10 or 11 (64-bit). An NVIDIA GPU with a recent driver is used
automatically when present; otherwise everything runs on the CPU.

Uninstall: Settings > Apps > Installed apps > VU3INI YourVoice > Uninstall.

VU3INI YourVoice is powered by VoiceStudio (AGPL-3.0); its complete source code
is installed in the "voicestudio" folder. See LICENSE and the About dialog for
every bundled component and licence.
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    args = ap.parse_args()
    dist = Path(args.dist)
    ver = version()
    setup = dist / setup_name(ver)
    if not setup.exists():
        print(f"Missing {setup}", file=sys.stderr)
        return 1
    slices = sorted(dist.glob(f"{setup.stem}-*.bin"))
    out = dist / zip_name(ver)
    tmp = out.with_suffix(".zip.partial")
    folder = f"VU3INI_YourVoice_Installer_v{ver}"
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
        for f in [setup, *slices]:
            print("  adding", f.name, flush=True)
            zf.write(f, f"{folder}/{f.name}")
        zf.writestr(f"{folder}/README.txt", README.format(ver=ver, setup=setup.name))
        lic = ROOT / "LICENSE"
        if lic.exists():
            zf.write(lic, f"{folder}/LICENSE.txt", compress_type=zipfile.ZIP_DEFLATED)
    tmp.replace(out)
    print(f"Wrote {out} ({out.stat().st_size / 2**30:.2f} GB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
