"""Offline-strict mode: block every outbound connection except loopback.

`install()` patches the socket layer of the current Python process. The shell
installs it in itself, and `backend_launcher.py` installs it in the engine
process before VoiceStudio is imported, so no Python code in either process
can reach the internet. The embedded browser gets the same rule from
`LoopbackOnlyInterceptor` in main_window.py.
"""
from __future__ import annotations

import ipaddress
import logging
import socket

log = logging.getLogger(__name__)

_LOCAL_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", ""}
_installed = False
_orig: dict = {}
_hostname = socket.gethostname()  # resolving our own name stays allowed


class OfflineModeError(ConnectionRefusedError):
    """Raised when offline-strict mode blocks an outbound connection."""


def is_loopback_host(host) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode(errors="ignore")
    host = str(host).strip("[]").lower()
    if host in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _check(address, family=None) -> None:
    if family == getattr(socket, "AF_UNIX", object()):
        return
    host = address[0] if isinstance(address, tuple) and address else address
    if not is_loopback_host(host):
        raise OfflineModeError(
            f"Offline-strict mode blocked a connection to {host!r}. "
            "Turn it off in Settings › Updates & Network to allow downloads."
        )


def install() -> None:
    global _installed
    if _installed:
        return
    _orig["connect"] = socket.socket.connect
    _orig["connect_ex"] = socket.socket.connect_ex
    _orig["sendto"] = socket.socket.sendto
    _orig["getaddrinfo"] = socket.getaddrinfo

    def connect(self, address):
        _check(address, self.family)
        return _orig["connect"](self, address)

    def connect_ex(self, address):
        _check(address, self.family)
        return _orig["connect_ex"](self, address)

    def sendto(self, data, *args):
        address = args[-1]
        _check(address, self.family)
        return _orig["sendto"](self, data, *args)

    def getaddrinfo(host, *args, **kwargs):
        # Refuse to even resolve public names: DNS itself leaks intent.
        own = host in (_hostname, _hostname.lower()) if isinstance(host, str) else False
        if not own and not is_loopback_host(host):
            raise OfflineModeError(f"Offline-strict mode blocked a DNS lookup for {host!r}.")
        return _orig["getaddrinfo"](host, *args, **kwargs)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.socket.sendto = sendto
    socket.getaddrinfo = getaddrinfo
    _installed = True
    log.info("Offline-strict network guard installed")


def uninstall() -> None:
    global _installed
    if not _installed:
        return
    socket.socket.connect = _orig["connect"]
    socket.socket.connect_ex = _orig["connect_ex"]
    socket.socket.sendto = _orig["sendto"]
    socket.getaddrinfo = _orig["getaddrinfo"]
    _installed = False


def installed() -> bool:
    return _installed


def offline_env() -> dict[str, str]:
    """Environment that makes Hugging Face and VoiceStudio stay offline."""
    return {
        "VU3INI_OFFLINE_STRICT": "1",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "HF_DATASETS_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "DO_NOT_TRACK": "1",
    }
