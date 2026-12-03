"""Bundled model verification and optional, checksum-verified downloads.

The release build writes `models/manifest.json` with the SHA-256 and size of
every bundled weight file. `verify_bundled()` re-hashes them. `download()`
fetches a Hugging Face repository and checks each large file against the
SHA-256 that the Hub publishes for it.
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)
MANIFEST = "manifest.json"
CHUNK = 4 * 2**20


def sha256_file(path: Path, progress: Callable[[int], None] | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            h.update(chunk)
            if progress:
                progress(len(chunk))
    return h.hexdigest()


@dataclass
class VerifyReport:
    checked: int = 0
    ok: int = 0
    missing: list[str] = field(default_factory=list)
    mismatched: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return self.checked > 0 and not self.missing and not self.mismatched

    def summary(self) -> str:
        if self.checked == 0:
            return "No model manifest found; nothing to verify."
        if self.passed:
            return f"All {self.ok} bundled model files verified (SHA-256)."
        return (f"{len(self.missing)} missing and {len(self.mismatched)} corrupted of "
                f"{self.checked} model files. Reinstall or re-download the model.")


def write_manifest(models_dir: Path, min_size: int = 1 * 2**20) -> dict:
    """Hash every model file above `min_size` (build time)."""
    entries = {}
    for f in sorted(models_dir.rglob("*")):
        if f.is_file() and f.name != MANIFEST and f.stat().st_size >= min_size:
            rel = f.relative_to(models_dir).as_posix()
            entries[rel] = {"sha256": sha256_file(f), "size": f.stat().st_size}
    data = {"files": entries}
    (models_dir / MANIFEST).write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


def verify_bundled(models_dir: Path, progress: Callable[[str], None] | None = None) -> VerifyReport:
    report = VerifyReport()
    try:
        manifest = json.loads((models_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return report
    for rel, meta in manifest.get("files", {}).items():
        report.checked += 1
        f = models_dir / rel
        if progress:
            progress(rel)
        if not f.exists():
            report.missing.append(rel)
        elif f.stat().st_size != meta["size"] or sha256_file(f) != meta["sha256"]:
            report.mismatched.append(rel)
        else:
            report.ok += 1
    return report


def installed_repos(models_dir: Path) -> list[str]:
    hub = models_dir / "hub"
    if not hub.is_dir():
        return []
    return sorted(p.name[len("models--"):].replace("--", "/") for p in hub.glob("models--*") if p.is_dir())


def download(repo_id: str, models_dir: Path, progress: Callable[[str], None] | None = None) -> VerifyReport:
    """Download `repo_id` into the HF cache under `models_dir` and verify it.

    Requires network access (offline-strict mode must be off).
    """
    from huggingface_hub import HfApi, snapshot_download  # noqa: PLC0415

    cache = models_dir / "hub"
    if progress:
        progress(f"Downloading {repo_id}…")
    local = Path(snapshot_download(repo_id, cache_dir=str(cache)))
    info = HfApi().model_info(repo_id, files_metadata=True)
    report = VerifyReport()
    for sib in info.siblings or []:
        lfs = getattr(sib, "lfs", None)
        sha = (lfs.get("sha256") if isinstance(lfs, dict) else getattr(lfs, "sha256", None)) if lfs else None
        if not sha:
            continue
        report.checked += 1
        f = local / sib.rfilename
        if progress:
            progress(f"Verifying {sib.rfilename}")
        if not f.exists():
            report.missing.append(sib.rfilename)
        elif sha256_file(f) != sha:
            report.mismatched.append(sib.rfilename)
        else:
            report.ok += 1
    return report
