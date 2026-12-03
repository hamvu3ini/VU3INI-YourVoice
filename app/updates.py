"""Optional update check against a JSON feed you host.

Feed format: {"version": "1.0.1", "url": "https://…/VU3INI_YourVoice_Installer_v1.0.1.zip",
              "sha256": "…", "notes": "…"}
The app never installs anything by itself: it tells the user and opens the page.
"""
from __future__ import annotations

import json
import re
import urllib.request


def parse_version(v: str) -> tuple:
    nums = [int(x) for x in re.findall(r"\d+", v.split("-")[0])[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def is_newer(remote: str, local: str) -> bool:
    return parse_version(remote) > parse_version(local)


def check(feed_url: str, current: str, timeout: float = 8) -> dict | None:
    """Return the feed entry when it offers a newer version, else None."""
    if not feed_url.lower().startswith("https://"):
        raise ValueError("The update feed must be an https:// URL")
    req = urllib.request.Request(feed_url, headers={"User-Agent": "VU3INI-YourVoice-Updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (https enforced above)
        data = json.loads(r.read().decode("utf-8"))
    return data if is_newer(str(data.get("version", "0")), current) else None
