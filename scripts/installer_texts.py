"""Write the installer's licence page (TERMS.txt) from app/legal.py.

Inno Setup reads .txt pages as UTF-8 only when they start with a BOM, so
both installer text files are (re)written with one.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.legal import terms_plain_text  # noqa: E402
from app.version import UPSTREAM_URL  # noqa: E402

AGPL_NOTE = f"""
------------------------------------------------------------------------
OPEN-SOURCE LICENCES

VU3INI YourVoice includes VoiceStudio ({UPSTREAM_URL}), licensed under the
GNU Affero General Public License v3.0. Its complete corresponding source code
is installed in the "voicestudio" folder, and the licence text is in LICENSE.
Every bundled library and model keeps its own licence; see Help > About >
Credits after installation. The default OmniVoice model weights are licensed
for non-commercial use only.
"""


def main() -> None:
    inst = ROOT / "installer"
    (inst / "TERMS.txt").write_text(terms_plain_text() + AGPL_NOTE, encoding="utf-8-sig")
    before = inst / "BEFORE_INSTALL.txt"
    before.write_text(before.read_text(encoding="utf-8-sig"), encoding="utf-8-sig")
    print("installer texts written")


if __name__ == "__main__":
    main()
