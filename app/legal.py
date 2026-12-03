"""Terms of Use, attributions and credits shown on the splash and About dialog.

Note on licensing: the bundled VoiceStudio code is AGPL-3.0, and AGPL forbids
adding further restrictions to it. The non-commercial terms below therefore
bind use of the package as a whole and the non-commercial model weights, while
section 5 states that the open-source licences prevail for their components.
Have a lawyer review this text before wide distribution.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from . import paths
from .version import APP_NAME, AUTHOR, CALLSIGN, UPSTREAM_URL

TERMS_VERSION = "1.0"

ACCEPT_NOTICE = (
    "By clicking Agree / OK, you confirm that you have read, understood, "
    "and agree to abide by these Terms of Use."
)

TERMS_TITLE = "Terms of Use & End-User Liability Disclosure"

TERMS_SECTIONS: list[tuple[str, str]] = [
    (
        "1. Personal & Non-Commercial Use Only",
        f"{APP_NAME} is provided for personal, educational and non-commercial research use. "
        "Commercial redistribution, resale, or use as part of a paid service or service-bureau "
        "deployment is not permitted under these Terms. The default VoiceStudio/OmniVoice speech "
        "model weights are themselves licensed for non-commercial use only (CC BY-NC); check the "
        "licence of every model before any other use.",
    ),
    (
        "2. Sole User Responsibility & Consent",
        "You assume full legal, ethical, civil and criminal responsibility for all audio, voice "
        "data, text, media, inputs and outputs that you process or generate with this software. "
        "You warrant that you hold explicit consent and all lawful rights for every voice and "
        "every recording you use, and that you will not use the software for impersonation, "
        "fraud, deception, defamation, harassment, non-consensual content, or any act that "
        "violates applicable law, including the Information Technology Act, 2000 (India), "
        "copyright law, and privacy and data-protection regulations. Synthetic speech must not "
        "be presented as a real person's genuine speech without that person's consent.",
    ),
    (
        "3. Disclaimer of Warranty",
        'The software is provided "AS IS" and "AS AVAILABLE", without warranty of any kind, '
        "express or implied, including warranties of merchantability, fitness for a particular "
        "purpose, accuracy and non-infringement.",
    ),
    (
        "4. Limitation of Liability",
        f"To the maximum extent permitted by law, the developer ({AUTHOR} — {CALLSIGN}) and the "
        "upstream authors shall not be liable for any misuse of the software, loss of data, or "
        "any direct, indirect, incidental, special or consequential damages arising from its use "
        "or inability to use it.",
    ),
    (
        "5. Open-Source Components",
        "This package bundles open-source software, including the VoiceStudio application "
        f"({UPSTREAM_URL}) licensed under the GNU Affero General Public License v3.0, together "
        "with libraries and models under their own licences (see Help › About › Credits). The "
        "complete corresponding source code of the bundled VoiceStudio version is included in "
        "the installation folder. Nothing in these Terms limits any right that those licences "
        "grant you; where these Terms conflict with an open-source licence, that licence "
        "prevails for the component it covers.",
    ),
    (
        "6. Privacy",
        "All processing runs on your computer. In offline-strict mode (the default) the "
        "application blocks every outbound network connection. Optional update checks and model "
        "downloads happen only when you turn them on in Settings.",
    ),
]


def terms_plain_text() -> str:
    body = "\n\n".join(f"{h}\n{t}" for h, t in TERMS_SECTIONS)
    return f"{TERMS_TITLE}\n\n{body}\n\n{ACCEPT_NOTICE}\n"


def terms_html(muted: str = "#475569") -> str:
    parts = [f"<p style='margin:0 0 4px 0'><b>{TERMS_TITLE}</b></p>"]
    for heading, text in TERMS_SECTIONS:
        parts.append(f"<p style='margin:4px 0 0 0'><b>{heading}</b><br>{text}</p>")
    return "".join(parts)


@dataclass(frozen=True)
class Credit:
    name: str
    who: str
    licence: str
    url: str = ""


# Core projects thanked by name on the splash screen and About dialog.
CORE_CREDITS: list[Credit] = [
    Credit("VoiceStudio", "Palash Debnath (debpalash) and the VoiceStudio contributors", "AGPL-3.0", UPSTREAM_URL),
    Credit("OmniVoice TTS model", "Han Zhu and the k2-fsa team (Next-gen Kaldi)", "Apache-2.0 code · CC BY-NC weights", "https://github.com/k2-fsa/OmniVoice"),
    Credit("sherpa-onnx", "Fangjun Kuang and the k2-fsa team", "Apache-2.0", "https://github.com/k2-fsa/sherpa-onnx"),
    Credit("PyTorch", "The PyTorch Foundation, Meta AI and contributors", "BSD-3-Clause", "https://pytorch.org"),
    Credit("Hugging Face Transformers & Hub", "Hugging Face, Inc. and contributors", "Apache-2.0", "https://huggingface.co"),
    Credit("faster-whisper / CTranslate2", "SYSTRAN, OpenNMT and contributors", "MIT", "https://github.com/SYSTRAN/faster-whisper"),
    Credit("OpenAI Whisper", "OpenAI", "MIT", "https://github.com/openai/whisper"),
    Credit("WhisperX", "Max Bain and contributors", "BSD-2-Clause", "https://github.com/m-bain/whisperX"),
    Credit("pyannote.audio", "Hervé Bredin and contributors", "MIT", "https://github.com/pyannote/pyannote-audio"),
    Credit("FFmpeg", "The FFmpeg developers (static build by zackees/ffmpeg_bins)", "GPL-3.0 build", "https://ffmpeg.org"),
    Credit("FastAPI & Uvicorn", "Sebastián Ramírez, Encode and contributors", "MIT / BSD-3-Clause", "https://fastapi.tiangolo.com"),
    Credit("Qt for Python (PySide6)", "The Qt Company and contributors", "LGPL-3.0", "https://www.qt.io/qt-for-python"),
    Credit("Python", "Python Software Foundation", "PSF-2.0", "https://www.python.org"),
    Credit("python-build-standalone & uv", "Astral Software and Gregory Szorc", "MPL-2.0 / Apache-2.0 / MIT", "https://github.com/astral-sh/python-build-standalone"),
    Credit("NVIDIA CUDA runtime & NVML", "NVIDIA Corporation", "NVIDIA EULA", "https://developer.nvidia.com/cuda-toolkit"),
    Credit("psutil", "Giampaolo Rodolà", "BSD-3-Clause", "https://github.com/giampaolo/psutil"),
    Credit("Inno Setup", "Jordan Russell and Martijn Laan", "Inno Setup License", "https://jrsoftware.org/isinfo.php"),
]


def bundled_credits() -> dict:
    """Credits generated at build time from every bundled package's metadata.

    Shape: {"upstream_contributors": [...], "packages": [{"name","version","author","license"}]}
    """
    try:
        return json.loads(paths.asset("credits.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"upstream_contributors": [], "packages": []}


def splash_attribution_html() -> str:
    names = "; ".join(f"<b>{c.name}</b> — {c.who}" for c in CORE_CREDITS)
    extra = bundled_credits()
    contributors = extra.get("upstream_contributors") or []
    pkg_count = len(extra.get("packages") or [])
    lines = [f"<p style='margin:0'><b>With gratitude to</b> {names}.</p>"]
    if contributors:
        lines.append(
            "<p style='margin:4px 0 0 0'><b>VoiceStudio contributors:</b> "
            + ", ".join(contributors)
            + ".</p>"
        )
    if pkg_count:
        lines.append(
            f"<p style='margin:4px 0 0 0'>…and the authors of all {pkg_count} bundled "
            "open-source packages, listed in Help › About › Credits.</p>"
        )
    return "".join(lines)
