"""Minimal HTTP client for the local VoiceStudio engine (stdlib only)."""
from __future__ import annotations

import json
import mimetypes
import uuid
import urllib.error
import urllib.request
from pathlib import Path


class EngineError(RuntimeError):
    def __init__(self, message: str, status: int = 0, detail=None):
        super().__init__(message)
        self.status = status
        self.detail = detail


def _multipart(fields: dict[str, str], files: dict[str, Path]) -> tuple[bytes, str]:
    boundary = f"----vu3ini{uuid.uuid4().hex}"
    out = bytearray()
    for name, value in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
    for name, path in files.items():
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        out += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{path.name}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n").encode()
        out += path.read_bytes() + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def _open(req: urllib.request.Request, timeout: float):
    # Loopback only: never let a system proxy see engine traffic.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("detail", body)
        except ValueError:
            detail = body
        raise EngineError(f"Engine error {exc.code}: {detail}", exc.code, detail) from exc
    except urllib.error.URLError as exc:
        raise EngineError(f"Engine not reachable: {exc.reason}") from exc


def health(base_url: str, timeout: float = 3) -> bool:
    try:
        with _open(urllib.request.Request(base_url + "/health"), timeout) as r:
            return r.status == 200
    except EngineError:
        return False


def transcribe(base_url: str, audio: Path, language: str = "auto", speakers: int | None = None,
               diarize: bool = True, timeout: float = 3600) -> dict:
    """POST /transcribe (VoiceStudio). Returns {"text", "segments", ...}."""
    fields = {"mode": "accurate", "diarize": "1" if diarize else "0"}
    if language and language != "auto":
        fields["language"] = language
    if speakers:
        fields["num_speakers"] = str(speakers)
    body, ctype = _multipart(fields, {"audio": audio})
    req = urllib.request.Request(base_url + "/transcribe", data=body, method="POST",
                                 headers={"Content-Type": ctype, "Accept": "application/json"})
    with _open(req, timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def speech(base_url: str, text: str, out: Path, voice: str = "default", fmt: str = "wav",
           language: str | None = None, timeout: float = 1800) -> Path:
    """POST /v1/audio/speech (OpenAI-compatible) and save the audio."""
    payload = {"model": "omnivoice", "input": text, "voice": voice, "response_format": fmt}
    if language and language != "auto":
        payload["language"] = language
    req = urllib.request.Request(base_url + "/v1/audio/speech", data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with _open(req, timeout) as r:
        out.write_bytes(r.read())
    return out


def licence_required(exc: EngineError) -> list[dict]:
    """Models VoiceStudio refuses to run until their licence is accepted."""
    d = exc.detail if isinstance(exc.detail, dict) else {}
    return d.get("models", []) if d.get("code") == "model_licence_required" else []


def accept_licence(base_url: str, repo_id: str, fingerprint: str, timeout: float = 30) -> None:
    """POST /models/licenses/accept. Only call this on the user's explicit decision."""
    body = json.dumps({"repo_id": repo_id, "fingerprint": fingerprint, "accepted": True}).encode()
    req = urllib.request.Request(base_url + "/models/licenses/accept", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with _open(req, timeout):
        pass
