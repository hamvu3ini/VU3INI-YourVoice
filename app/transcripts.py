"""Read transcripts that VoiceStudio exports and write them in the user's formats.

Input : .srt, .vtt, or .json (VoiceStudio / Whisper "segments" with
        start, end, text and optional speaker).
Output: .txt, .srt, .vtt, .json, .docx with the chosen timestamp format.
SRT and VTT always use their standard timestamps because players require them.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Segment:
    start: float
    end: float
    text: str
    speaker: str = ""


# ---------------------------------------------------------------- timestamps
def format_timestamp(seconds: float, fmt: str) -> str:
    seconds = max(0.0, float(seconds))
    ms_total = int(round(seconds * 1000))
    h, rem = divmod(ms_total, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    if fmt == "HH:MM:SS.mmm":
        return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"
    if fmt == "HH:MM:SS":
        return f"{h:02d}:{m:02d}:{s:02d}"
    if fmt == "MM:SS":
        return f"{h * 60 + m:02d}:{s:02d}"
    if fmt == "seconds":
        return f"{seconds:.3f}"
    if fmt == "disabled":
        return ""
    raise ValueError(f"Unknown timestamp format: {fmt}")


def srt_time(seconds: float) -> str:
    return format_timestamp(seconds, "HH:MM:SS.mmm").replace(".", ",")


def vtt_time(seconds: float) -> str:
    return format_timestamp(seconds, "HH:MM:SS.mmm")


_TS = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")


def parse_time(text: str) -> float:
    m = _TS.search(text)
    if not m:
        raise ValueError(f"Bad timestamp: {text!r}")
    h, mi, s, ms = m.groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


# ------------------------------------------------------------------- reading
_SPEAKER = re.compile(r"^\s*\[?([A-Za-z][\w .-]{0,30}?)\]?:\s+(.*)$", re.S)


def _split_speaker(text: str) -> tuple[str, str]:
    m = _SPEAKER.match(text)
    if m and m.group(1).upper().startswith(("SPEAKER", "SPK", "S")):
        return m.group(1), m.group(2)
    return "", text


def read_cues(text: str) -> list[Segment]:
    """Parse SRT or WebVTT text."""
    segs: list[Segment] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("﻿", "").strip())
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip()]
        idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if idx is None:
            continue
        a, b = lines[idx].split("-->")[:2]
        body = " ".join(lines[idx + 1 :]).strip()
        body = re.sub(r"<v\s+([^>]+)>", r"\1: ", body)
        body = re.sub(r"<[^>]+>", "", body)
        speaker, body = _split_speaker(body)
        segs.append(Segment(parse_time(a), parse_time(b.split()[0]), body, speaker))
    return segs


def read_json(data) -> list[Segment]:
    if isinstance(data, dict):
        data = data.get("segments") or data.get("chunks") or data.get("results") or []
    segs = []
    for item in data:
        start = item.get("start", item.get("timestamp", [0, 0])[0] if isinstance(item.get("timestamp"), list) else 0)
        end = item.get("end", item.get("timestamp", [0, 0])[1] if isinstance(item.get("timestamp"), list) else start)
        segs.append(Segment(float(start or 0), float(end or start or 0), str(item.get("text", "")).strip(), str(item.get("speaker", "") or "")))
    return segs


def read_file(path: str | Path) -> list[Segment]:
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        return read_json(json.loads(text))
    return read_cues(text)


# ------------------------------------------------------------------- writing
def _label(seg: Segment) -> str:
    return f"{seg.speaker}: " if seg.speaker else ""


def to_txt(segs: list[Segment], ts_fmt: str) -> str:
    out = []
    for s in segs:
        stamp = format_timestamp(s.start, ts_fmt)
        out.append(f"[{stamp}] {_label(s)}{s.text}" if stamp else f"{_label(s)}{s.text}")
    return "\n".join(out) + "\n"


def to_srt(segs: list[Segment]) -> str:
    return "\n".join(
        f"{i}\n{srt_time(s.start)} --> {srt_time(s.end)}\n{_label(s)}{s.text}\n" for i, s in enumerate(segs, 1)
    )


def to_vtt(segs: list[Segment]) -> str:
    body = "\n".join(
        f"{vtt_time(s.start)} --> {vtt_time(s.end)}\n" + (f"<v {s.speaker}>{s.text}" if s.speaker else s.text) + "\n"
        for s in segs
    )
    return "WEBVTT\n\n" + body


def to_json(segs: list[Segment], ts_fmt: str) -> str:
    rows = []
    for s in segs:
        row = asdict(s)
        if ts_fmt != "disabled":
            row["start_label"] = format_timestamp(s.start, ts_fmt)
            row["end_label"] = format_timestamp(s.end, ts_fmt)
        rows.append(row)
    return json.dumps({"segments": rows}, ensure_ascii=False, indent=2)


def write_docx(segs: list[Segment], ts_fmt: str, dest: Path, title: str) -> None:
    from docx import Document  # noqa: PLC0415  (python-docx)
    from docx.shared import Pt  # noqa: PLC0415

    doc = Document()
    doc.add_heading(title, level=1)
    for s in segs:
        para = doc.add_paragraph()
        stamp = format_timestamp(s.start, ts_fmt)
        if stamp:
            r = para.add_run(f"[{stamp}] ")
            r.font.size = Pt(9)
        if s.speaker:
            para.add_run(f"{s.speaker}: ").bold = True
        para.add_run(s.text)
    doc.save(str(dest))


def render_name(template: str, source: Path, now: _dt.datetime | None = None) -> str:
    now = now or _dt.datetime.now()
    name = template.format(stem=source.stem, date=now.strftime("%Y-%m-%d"), time=now.strftime("%H%M%S"))
    return re.sub(r'[<>:"/\\|?*]', "_", name)


def export(segs: list[Segment], formats: list[str], out_dir: Path, base_name: str, ts_fmt: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for fmt in formats:
        dest = out_dir / f"{base_name}.{fmt}"
        if fmt == "txt":
            dest.write_text(to_txt(segs, ts_fmt), encoding="utf-8")
        elif fmt == "srt":
            dest.write_text(to_srt(segs), encoding="utf-8")
        elif fmt == "vtt":
            dest.write_text(to_vtt(segs), encoding="utf-8")
        elif fmt == "json":
            dest.write_text(to_json(segs, ts_fmt), encoding="utf-8")
        elif fmt == "docx":
            write_docx(segs, ts_fmt, dest, base_name)
        else:
            continue  # audio formats are produced by the engine itself
        written.append(dest)
    return written
