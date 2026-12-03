"""Increment the semantic version in VERSION.

    python scripts/bump_version.py patch   # 1.0.0 -> 1.0.1
    python scripts/bump_version.py minor   # 1.0.1 -> 1.1.0
    python scripts/bump_version.py major   # 1.1.0 -> 2.0.0
    python scripts/bump_version.py show    # print the current version
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

VERSION_FILE = Path(__file__).resolve().parent.parent / "VERSION"


def bump(current: str, part: str) -> str:
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", current.strip())
    if not m:
        raise ValueError(f"VERSION must look like 1.2.3, got {current!r}")
    major, minor, patch = map(int, m.groups())
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError("part must be major, minor or patch")


def main(argv: list[str]) -> int:
    part = argv[1] if len(argv) > 1 else "show"
    current = VERSION_FILE.read_text(encoding="utf-8").strip()
    if part == "show":
        print(current)
        return 0
    new = bump(current, part)
    VERSION_FILE.write_text(new + "\n", encoding="utf-8")
    print(new)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
