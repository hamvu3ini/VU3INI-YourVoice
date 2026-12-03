"""Starts, watches and restarts the VoiceStudio engine without a console window."""
from __future__ import annotations

import logging
import os
import socket
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkProxy, QNetworkReply, QNetworkRequest

from . import compute, netguard, paths

log = logging.getLogger(__name__)

HEALTH_TIMEOUT_S = 420  # first start imports torch and loads weights
HEALTH_INTERVAL_MS = 1000
WARMUP_TIMEOUT_MS = 240_000  # upstream probes give up after 120 s each


def free_port(preferred: int = 8765) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No free local port")


def _engine_logger() -> logging.Logger:
    lg = logging.getLogger("vu3ini.engine")
    if not lg.handlers:
        paths.logs_dir().mkdir(parents=True, exist_ok=True)
        h = RotatingFileHandler(paths.logs_dir() / "engine.log", maxBytes=5 * 2**20, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        lg.addHandler(h)
        lg.setLevel(logging.INFO)
        lg.propagate = False
    return lg


class BackendSupervisor(QObject):
    state_changed = Signal(str)        # starting | warming | ready | restarting | stopped | failed
    status_text = Signal(str)          # human-readable progress line
    ready = Signal(str)                # base URL
    failed = Signal(str)               # reason
    log_line = Signal(str)
    oom_fallback = Signal(str)         # banner text after switching to CPU

    def __init__(self, config, manager: compute.ComputeManager, parent=None):
        super().__init__(parent)
        self.config = config
        self.manager = manager
        self.proc: QProcess | None = None
        self.port = 0
        self.base_url = ""
        self.plan: compute.ComputePlan | None = None
        self.state = "stopped"
        self.last_error = ""
        self._buf = b""
        self._deadline = 0.0
        self._restarting = False
        self._oom_handled = False
        self._net = QNetworkAccessManager(self)
        self._net.setProxy(QNetworkProxy(QNetworkProxy.NoProxy))  # never route loopback via a system proxy
        self._health = QTimer(self, interval=HEALTH_INTERVAL_MS)
        self._health.timeout.connect(self._poll_health)
        self._warm_ticker = QTimer(self, interval=1000)
        self._warm_ticker.timeout.connect(self._warm_tick)
        self._warm_reply: QNetworkReply | None = None
        self._warm_started = 0.0
        self._elog = _engine_logger()

    # ---- environment -------------------------------------------------
    def available(self) -> tuple[bool, str]:
        py = paths.runtime_python(windowed=os.name == "nt")
        main = paths.upstream_backend_dir() / "main.py"
        if not py.exists():
            return False, f"Bundled Python runtime not found at {py}"
        if not main.exists():
            return False, f"VoiceStudio engine not found at {main}"
        return True, ""

    def build_env(self, plan: compute.ComputePlan) -> dict[str, str]:
        env = dict(os.environ)
        data_dir = paths.default_data_dir()
        data_dir.mkdir(parents=True, exist_ok=True)
        models = Path(self.config.model_dir())
        ffmpeg = paths.ffmpeg_dir()
        env.update(
            {
                "PYTHONUTF8": "1",
                "PYTHONIOENCODING": "utf-8",
                "PYTHONUNBUFFERED": "1",
                "PYTHONNOUSERSITE": "1",
                "OMNIVOICE_PORT": str(self.port),
                "OMNIVOICE_BIND_HOST": "127.0.0.1",
                "OMNIVOICE_DATA_DIR": str(data_dir),
                "OMNIVOICE_FRONTEND_DIST": str(paths.frontend_dist()),
                "HF_HOME": str(models),
                "HF_HUB_CACHE": str(models / "hub"),
                "VU3INI_BACKEND_DIR": str(paths.upstream_backend_dir()),
                "VU3INI_PARENT_PID": str(os.getpid()),
            }
        )
        if (ffmpeg / "ffmpeg.exe").exists():
            env["FFMPEG_PATH"] = str(ffmpeg / "ffmpeg.exe")
            env["PATH"] = str(ffmpeg) + os.pathsep + env.get("PATH", "")
        env.update(self.manager.backend_env(plan))
        if self.config.get("network.offline_strict", True):
            env.update(netguard.offline_env())
        else:
            for k in netguard.offline_env():
                env.pop(k, None)
        return env

    # ---- lifecycle ---------------------------------------------------
    def start(self) -> None:
        ok, why = self.available()
        if not ok:
            self._set_state("failed")
            self._fail(why)
            return
        self.plan = self.manager.plan()
        self.port = free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        env = QProcessEnvironment()
        for k, v in self.build_env(self.plan).items():
            env.insert(k, v)

        proc = QProcess(self)
        proc.setProcessEnvironment(env)
        proc.setWorkingDirectory(str(paths.APP_ROOT))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read_output)
        proc.finished.connect(self._on_finished)
        self.proc = proc
        self._buf = b""
        self._oom_handled = False
        self._set_state("starting")
        self.status_text.emit(f"Starting the voice engine on {self.plan.badge} — {self.plan.reason}")
        self._elog.info("=== engine start: %s (%s) port %s", self.plan.badge, self.plan.reason, self.port)
        # pythonw.exe is a GUI-subsystem build: no console window, while QProcess
        # still captures its output through pipes.
        exe = paths.runtime_python(windowed=os.name == "nt")
        proc.start(str(exe), ["-X", "utf8", "-m", "app.backend_launcher"])
        self._deadline = time.monotonic() + HEALTH_TIMEOUT_S
        self._health.start()

    def stop(self, timeout_ms: int = 8000) -> None:
        self._health.stop()
        self._cancel_warm_up()
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            proc.finished.disconnect(self._on_finished)
        except (RuntimeError, TypeError):
            pass
        if proc.state() != QProcess.NotRunning:
            _kill_tree(proc.processId())
            proc.kill()
            proc.waitForFinished(timeout_ms)
        self._set_state("stopped")

    def restart(self, reason: str = "") -> None:
        self._set_state("restarting")
        if reason:
            self.status_text.emit(reason)
        self.stop()
        self.start()

    # ---- monitoring --------------------------------------------------
    def _fail(self, reason: str) -> None:
        self.last_error = reason
        self.failed.emit(reason)

    def _set_state(self, state: str) -> None:
        self.state = state
        self.state_changed.emit(state)

    def _read_output(self) -> None:
        if self.proc is None:
            return
        self._buf += bytes(self.proc.readAllStandardOutput())
        *lines, self._buf = self._buf.split(b"\n")
        for raw in lines:
            line = raw.decode("utf-8", errors="replace").rstrip()
            if not line:
                continue
            self._elog.info(line)
            self.log_line.emit(line)
            self.handle_line(line)

    def handle_line(self, line: str) -> None:
        """React to one engine log line (public for tests)."""
        if (
            not self._oom_handled
            and self.plan is not None
            and self.plan.device == "cuda"
            and compute.is_oom_log_line(line)
            and self.config.get("compute.auto_cpu_fallback", True)
        ):
            self._oom_handled = True
            msg = ("GPU memory ran out. VoiceStudio is restarting on the CPU and will "
                   "resume checkpointed dubbing and long-form jobs; press Generate again "
                   "for a short clip. Your files are safe.")
            self.manager.force_cpu("Switched to CPU after the GPU ran out of memory")
            self.oom_fallback.emit(msg)
            QTimer.singleShot(1500, lambda: self.restart("Restarting the engine on the CPU…"))

    def _poll_health(self) -> None:
        if time.monotonic() > self._deadline:
            self._health.stop()
            self._set_state("failed")
            self._fail("The voice engine did not become ready in time. See Tools › Open logs.")
            return
        reply = self._net.get(QNetworkRequest(QUrl(self.base_url + "/health")))
        reply.finished.connect(lambda r=reply: self._health_reply(r))

    def _health_reply(self, reply: QNetworkReply) -> None:
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        reply.deleteLater()
        if code == 200 and self.state == "starting":
            self._health.stop()
            self._warm_up()
        elif code == 503:
            self.status_text.emit("Loading models and libraries…")

    def _warm_up(self) -> None:
        """Let VoiceStudio finish its engine scan before the workspace is shown.

        On first launch GET /engines spends ~40 s proving, in child processes,
        that PyTorch and CTranslate2 import; the web UI would sit on a bare
        "Loading…" meanwhile. The scan result is cached by the engine, so the
        workspace then opens straight away. Any reply, error or timeout ends
        the wait: the scan only speeds up the first view, it never blocks it.
        """
        self._cancel_warm_up()
        self._set_state("warming")
        self._warm_started = time.monotonic()
        self._warm_tick()
        self._warm_ticker.start()
        req = QNetworkRequest(QUrl(self.base_url + "/engines"))
        req.setTransferTimeout(WARMUP_TIMEOUT_MS)
        self._warm_reply = self._net.get(req)
        self._warm_reply.finished.connect(self._warm_done)

    def _warm_tick(self) -> None:
        if self.state == "warming":
            secs = int(time.monotonic() - self._warm_started)
            self.status_text.emit(f"Checking speech engines — the first launch can take about a minute ({secs}s)")

    def _warm_done(self) -> None:
        reply, self._warm_reply = self._warm_reply, None
        self._warm_ticker.stop()
        if reply is None:
            return
        code = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute)
        reply.deleteLater()
        self._elog.info("=== engine scan finished: HTTP %s after %.1f s", code, time.monotonic() - self._warm_started)
        if self.state == "warming":
            self._mark_ready()

    def _cancel_warm_up(self) -> None:
        self._warm_ticker.stop()
        reply, self._warm_reply = self._warm_reply, None
        if reply is not None:
            reply.finished.disconnect(self._warm_done)
            reply.abort()
            reply.deleteLater()

    def _mark_ready(self) -> None:
        self._set_state("ready")
        self.status_text.emit(f"Engine ready on {self.plan.badge}")
        self.ready.emit(self.base_url)

    def _on_finished(self, exit_code: int, _status) -> None:
        self._health.stop()
        self._cancel_warm_up()
        if self.state in ("stopped", "restarting"):
            return
        self._set_state("failed")
        self._fail(f"The voice engine stopped unexpectedly (exit code {exit_code}). See Tools › Open logs.")


def _kill_tree(pid: int) -> None:
    if not pid:
        return
    try:
        import psutil  # noqa: PLC0415

        parent = psutil.Process(pid)
        for child in parent.children(recursive=True):
            child.kill()
    except Exception:
        pass
