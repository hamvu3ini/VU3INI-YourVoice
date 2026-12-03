"""VU3INI YourVoice verification suite.

    pytest tests -q                       # unit + integration (no payload needed)
    VU3INI_E2E=1 VU3INI_PAYLOAD=C:\\VU3INI_build\\payload pytest tests -q
                                          # + end-to-end on the real engine

Sections: offline startup · splash gate · theme/footer/settings ·
pipelines · CUDA OOM fallback · help/about · packaging verification.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import socket
import struct
import threading
import time
import wave
import zipfile
from pathlib import Path

import pytest

E2E = os.environ.get("VU3INI_E2E") == "1"


# ======================================================================
# helpers
# ======================================================================
class FakeGpu:
    def __init__(self, index=0, name="NVIDIA Test GPU", total_mb=8192):
        from app.compute import GpuInfo

        self.info = GpuInfo(index, name, total_mb, total_mb - 512, 512, 3, 50, "999.99")


class FakeTelemetry:
    def __init__(self, gpus=()):
        self._gpus = [g.info for g in gpus]

    def gpus(self):
        return list(self._gpus)

    def snapshot(self):
        return {"cpu_percent": 5.0, "ram_used_gb": 4.0, "ram_total_gb": 16.0, "gpus": self.gpus()}


class OutOfMemoryError(RuntimeError):
    """Stands in for torch.cuda.OutOfMemoryError (matched by class name)."""


def make_manager(config, gpus=(FakeGpu(),)):
    from app.compute import ComputeManager

    return ComputeManager(config, telemetry=FakeTelemetry(gpus))


def make_window(qapp, config, gpus=(FakeGpu(),)):
    from app.backend import BackendSupervisor
    from app.main_window import MainWindow

    manager = make_manager(config, gpus)
    sup = BackendSupervisor(config, manager)
    win = MainWindow(config, manager, sup, embed_web=False)
    return win, manager, sup


def sine_wav(path: Path, seconds=1.0, rate=16000, freq=440.0) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / rate)))
                         for i in range(int(seconds * rate)))
        w.writeframes(frames)
    return path


def local_server():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    return srv


# ======================================================================
# 1. offline startup
# ======================================================================
class TestOfflineStartup:
    def test_guard_blocks_internet_and_allows_loopback(self):
        from app import netguard

        srv = local_server()
        netguard.install()
        try:
            with pytest.raises(netguard.OfflineModeError):
                socket.create_connection(("example.com", 443), timeout=2)
            with pytest.raises(netguard.OfflineModeError):
                s = socket.socket()
                s.connect(("93.184.216.34", 80))
            with pytest.raises(netguard.OfflineModeError):
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("8.8.8.8", 53))
            c = socket.create_connection(srv.getsockname(), timeout=2)  # loopback still works
            c.close()
        finally:
            netguard.uninstall()
            srv.close()

    def test_guard_uninstall_restores_socket(self):
        from app import netguard

        orig = socket.socket.connect
        netguard.install()
        assert socket.socket.connect is not orig
        netguard.uninstall()
        assert socket.socket.connect is orig

    def test_loopback_detection(self):
        from app.netguard import is_loopback_host

        for h in ("127.0.0.1", "localhost", "::1", "[::1]", "127.8.8.8"):
            assert is_loopback_host(h)
        for h in ("example.com", "8.8.8.8", "192.168.1.5", "cdn.jsdelivr.net"):
            assert not is_loopback_host(h)

    def test_app_starts_with_network_disabled(self, qapp, config, tmp_path, monkeypatch):
        """The whole shell comes up while every outbound socket is blocked."""
        from app import netguard

        monkeypatch.setenv("VU3INI_PAYLOAD", str(tmp_path / "missing"))  # graceful-failure path

        netguard.install()
        try:
            win, _m, sup = make_window(qapp, config)
            win.show()
            sup.start()  # no payload in this test: must fail gracefully, not crash
            qapp.processEvents()
            assert sup.state == "failed"
            assert win.stack.currentIndex() == 2
            assert "runtime" in sup.last_error.lower()
            win.close()
        finally:
            netguard.uninstall()

    def test_engine_env_is_offline_in_strict_mode(self, qapp, config):
        from app.backend import BackendSupervisor

        mgr = make_manager(config)
        sup = BackendSupervisor(config, mgr)
        env = sup.build_env(mgr.plan())
        for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "VU3INI_OFFLINE_STRICT"):
            assert env[k] == "1"
        assert env["OMNIVOICE_BIND_HOST"] == "127.0.0.1"
        config.set("network.offline_strict", False)
        env = sup.build_env(mgr.plan())
        assert "HF_HUB_OFFLINE" not in env

    def test_web_interceptor_blocks_remote_requests(self, qapp, config):
        from PySide6.QtCore import QUrl

        from app.main_window import _make_interceptor

        class Info:
            def __init__(self, url):
                self.url, self.blocked = QUrl(url), False

            def requestUrl(self):  # noqa: N802
                return self.url

            def block(self, flag):
                self.blocked = flag

        icpt = _make_interceptor(config)
        remote, local = Info("https://cdn.example.com/x.js"), Info("http://127.0.0.1:8765/app.js")
        icpt.interceptRequest(remote)
        icpt.interceptRequest(local)
        assert remote.blocked and not local.blocked


# ======================================================================
# 2. splash screen gate
# ======================================================================
class TestSplash:
    def test_geometry_is_4_by_3_inches(self, qapp, config):
        from app.splash import SplashGate

        s = SplashGate(config)
        assert (s.width(), s.height()) == (384, 288)
        assert s.physical_size_inches() == (4.0, 3.0)
        assert s.minimumSize() == s.maximumSize()  # not resizable
        assert s.windowFlags() & s.windowFlags().__class__.FramelessWindowHint

    def test_rendering_contains_branding_and_attributions(self, qapp, config):
        from app.splash import SplashGate
        from app.version import __version__

        s = SplashGate(config)
        assert s.title.text() == "VU3INI YourVoice"
        assert s.version.text() == f"v{__version__}"
        assert s.creator.text() == "Sasanka Boruah — VU3INI"
        text = s.terms.toPlainText()
        for name in ("VoiceStudio", "Palash Debnath", "Han Zhu", "k2-fsa", "PyTorch", "FFmpeg", "Hugging Face", "Qt"):
            assert name in text, name
        for clause in ("Personal & Non-Commercial Use Only", "Sole User Responsibility & Consent",
                       "Disclaimer of Warranty", "Limitation of Liability", "Information Technology Act, 2000"):
            assert clause in text, clause
        assert s.notice.text().startswith("By clicking Agree / OK, you confirm")
        img = s.grab()
        assert not img.isNull() and img.width() >= 384

    def test_terms_are_legible_in_scroll_viewport(self, qapp, config):
        from app.splash import SplashGate

        s = SplashGate(config)
        s.show()
        qapp.processEvents()
        bar = s.terms.verticalScrollBar()
        assert bar.maximum() > 0, "long terms must scroll rather than clip"
        assert 'font-size: 7.5pt' in s.terms.styleSheet()  # readable size, scrolls instead of shrinking

    def test_agree_accepts_and_records(self, qapp, config):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog

        from app import legal
        from app.splash import SplashGate

        s = SplashGate(config)
        QTimer.singleShot(50, s.agree_btn.click)
        assert s.exec() == QDialog.Accepted
        assert config.get("legal.accepted_terms_version") == legal.TERMS_VERSION

    def test_decline_rejects_and_blocks(self, qapp, config):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QDialog

        from app.splash import SplashGate

        s = SplashGate(config)
        assert s.isModal()
        QTimer.singleShot(50, s.decline_btn.click)
        assert s.exec() == QDialog.Rejected
        assert config.get("legal.accepted_terms_version") == ""

    def test_escape_declines(self, qapp, config):
        from PySide6.QtCore import QTimer, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QDialog

        from app.splash import SplashGate

        s = SplashGate(config)
        QTimer.singleShot(50, lambda: QTest.keyClick(s, Qt.Key_Escape))
        assert s.exec() == QDialog.Rejected

    def test_gate_shown_every_start_by_default(self, qapp, config):
        from app import legal
        from app.splash import SplashGate

        config.set("legal.accepted_terms_version", legal.TERMS_VERSION)
        assert not SplashGate(config).quick_mode
        config.set("appearance.always_show_terms", False)
        assert SplashGate(config).quick_mode
        config.set("legal.accepted_terms_version", "0.9")  # new terms -> full gate again
        assert not SplashGate(config).quick_mode


# ======================================================================
# 3. theme, footer, settings
# ======================================================================
class TestThemeFooterSettings:
    def test_theme_toggle_switches_and_persists(self, qapp, config):
        from app import theme
        from app.config import Config

        theme.apply(qapp, "light", "Segoe UI", 10)
        win, _m, _s = make_window(qapp, config)
        assert theme.current().name == "light"
        win.toggle_theme()
        assert theme.current().name == "dark"
        assert "#0F172A" in qapp.styleSheet()
        assert Config().get("appearance.theme") == "dark"  # survives a restart
        win.toggle_theme()
        assert theme.current().name == "light"
        assert "#FFFFFF" in qapp.styleSheet()
        win.close()

    def test_palettes_match_spec(self):
        from app.theme import DARK, LIGHT

        assert (LIGHT.bg, LIGHT.surface, LIGHT.border, LIGHT.accent, LIGHT.accent_strong) == \
            ("#FFFFFF", "#F1F5F9", "#CBD5E1", "#38BDF8", "#0284C7")
        assert (DARK.bg, DARK.surface, DARK.border, DARK.accent) == ("#0F172A", "#1E293B", "#334155", "#38BDF8")

    def test_footer_credit_on_every_screen(self, qapp, config):
        win, _m, _s = make_window(qapp, config)
        win.show()
        for page in range(win.stack.count()):
            win.stack.setCurrentIndex(page)
            qapp.processEvents()
            assert win.footer_credit.text() == "By Sasanka Boruah -VU3INI"
            assert win.footer_credit.isVisible()
            geo = win.footer_credit.mapTo(win, win.footer_credit.rect().bottomLeft())
            assert geo.x() < 40 and geo.y() > win.height() - 40  # bottom-left
        win.close()

    def test_header_has_logo_title_and_badge(self, qapp, config):
        win, _m, _s = make_window(qapp, config)
        win.show()
        qapp.processEvents()
        assert not win.logo.pixmap().isNull()
        assert win.logo.mapTo(win, win.logo.rect().topLeft()).x() < 40
        assert win.title_label.text() == "VU3INI YourVoice"
        assert win.badge.text() in ("GPU", "Hybrid", "CPU")
        win.close()

    def test_settings_persist_across_instances(self, config):
        from app.config import Config

        config.set("compute.mode", "hybrid")
        config.set("output.timestamp_format", "MM:SS")
        config.set("audio.max_speakers", 6)
        fresh = Config()
        assert fresh.get("compute.mode") == "hybrid"
        assert fresh.get("output.timestamp_format") == "MM:SS"
        assert fresh.get("audio.max_speakers") == 6
        assert fresh.path.name == "config.json" and fresh.path.parent.name == "roaming"

    def test_corrupt_config_falls_back_to_defaults(self, config):
        from app.config import DEFAULTS, Config

        config.path.parent.mkdir(parents=True, exist_ok=True)
        config.path.write_text("{ not json", encoding="utf-8")
        fresh = Config()
        assert fresh.get("compute.mode") == DEFAULTS["compute"]["mode"]
        assert config.path.with_suffix(".json.bad").exists()

    def test_settings_dialog_applies_every_tab(self, qapp, config):
        from app.config import Config
        from app.settings_dialog import SettingsDialog, needs_restart

        dlg = SettingsDialog(config, make_manager(config))
        assert dlg.tabs.count() == 6
        dlg.w["compute.mode"].setCurrentIndex(dlg.w["compute.mode"].findData("cpu"))
        dlg.w["appearance.ui_font_size"].setValue(12)
        dlg.w["output.timestamp_format"].setCurrentIndex(dlg.w["output.timestamp_format"].findData("seconds"))
        dlg.w["audio.input_language"].setCurrentIndex(dlg.w["audio.input_language"].findData("as"))
        dlg.w["network.offline_strict"].setChecked(True)
        changed = dlg.apply()
        assert {"compute.mode", "appearance.ui_font_size", "output.timestamp_format", "audio.input_language"} <= changed
        assert needs_restart(changed)
        fresh = Config()
        assert fresh.get("compute.mode") == "cpu"
        assert fresh.get("appearance.ui_font_size") == 12
        assert fresh.get("audio.input_language") == "as"


# ======================================================================
# 4. pipelines
# ======================================================================
class TestPipelines:
    SRT = "1\n00:00:01,250 --> 00:00:03,000\nSPEAKER_00: Hello world\n\n2\n00:01:02,005 --> 00:01:04,500\nSecond line\n"

    def test_timestamp_formats(self):
        from app.transcripts import format_timestamp

        assert format_timestamp(3723.456, "HH:MM:SS.mmm") == "01:02:03.456"
        assert format_timestamp(3723.456, "HH:MM:SS") == "01:02:03"
        assert format_timestamp(3723.456, "MM:SS") == "62:03"
        assert format_timestamp(3723.456, "seconds") == "3723.456"
        assert format_timestamp(3723.456, "disabled") == ""

    def test_transcript_round_trip_all_formats(self, tmp_path):
        from app import transcripts as t

        segs = t.read_cues(self.SRT)
        assert [s.speaker for s in segs] == ["SPEAKER_00", ""]
        assert segs[1].start == pytest.approx(62.005)
        written = t.export(segs, ["txt", "srt", "vtt", "json", "docx", "wav"], tmp_path, "demo", "HH:MM:SS")
        assert sorted(p.suffix for p in written) == [".docx", ".json", ".srt", ".txt", ".vtt"]
        assert t.read_file(tmp_path / "demo.srt")[1].text == "Second line"
        assert t.read_file(tmp_path / "demo.vtt")[0].speaker == "SPEAKER_00"
        assert t.read_file(tmp_path / "demo.json")[0].end == pytest.approx(3.0)
        assert (tmp_path / "demo.txt").read_text(encoding="utf-8").startswith("[00:00:01] SPEAKER_00: Hello world")
        assert zipfile.is_zipfile(tmp_path / "demo.docx")

    def test_name_template(self):
        import datetime as dt

        from app.transcripts import render_name

        n = render_name("{stem}_{date}_{time}", Path("talk:1.wav"), dt.datetime(2026, 12, 3, 9, 5, 7))
        assert n == "talk_1_2026-12-03_090507"

    def test_hybrid_pipeline_overlaps_cpu_and_gpu(self, config):
        from app.compute import HybridPipeline

        mgr = make_manager(config)
        cpu_threads, gpu_threads, active = set(), set(), {"cpu": 0, "gpu": 0, "overlap": False}
        lock = threading.Lock()

        def cpu_stage(x):
            with lock:
                active["cpu"] += 1
                active["overlap"] |= active["gpu"] > 0
            cpu_threads.add(threading.current_thread().name)
            time.sleep(0.03)
            with lock:
                active["cpu"] -= 1
            return x * 2

        def gpu_stage(x, device):
            with lock:
                active["gpu"] += 1
                active["overlap"] |= active["cpu"] > 0
            gpu_threads.add(threading.current_thread().name)
            time.sleep(0.03)
            with lock:
                active["gpu"] -= 1
            return (x, device)

        res = HybridPipeline(mgr, cpu_workers=3).run(range(8), cpu_stage, gpu_stage)
        assert res == [(i * 2, "cuda") for i in range(8)]
        assert active["overlap"], "CPU preprocessing must run while the GPU stage works"
        assert all(n.startswith("vu3ini-cpu") for n in cpu_threads)

    def test_cpu_preprocessing_with_ffmpeg(self, tmp_path):
        from app.tools_dialog import ffmpeg_exe, preprocess

        if not shutil.which(ffmpeg_exe()) and not Path(ffmpeg_exe()).exists():
            pytest.skip("ffmpeg not available")
        src = sine_wav(tmp_path / "tone.wav", seconds=1.0, rate=44100)
        out = preprocess(src, 16000, 0.5, tmp_path)
        with wave.open(str(out)) as w:
            assert w.getframerate() == 16000 and w.getnchannels() == 1
            assert abs(w.getnframes() / 16000 - 1.0) < 0.05


# ======================================================================
# 5. CUDA OOM fallback
# ======================================================================
class TestOomFallback:
    def test_oom_detection(self):
        from app.compute import is_cuda_oom, is_oom_log_line

        assert is_cuda_oom(OutOfMemoryError("CUDA out of memory. Tried to allocate 2.00 GiB"))
        assert is_cuda_oom(RuntimeError("CUBLAS_STATUS_ALLOC_FAILED when calling cublasCreate"))
        wrapped = RuntimeError("generation failed")
        wrapped.__cause__ = OutOfMemoryError("x")
        assert is_cuda_oom(wrapped)
        assert not is_cuda_oom(ValueError("bad input"))
        assert is_oom_log_line("torch.OutOfMemoryError: CUDA out of memory. Tried to allocate 20.00 MiB")

    def test_run_with_fallback_moves_to_cpu(self, config, monkeypatch):
        from app import compute

        freed = []
        monkeypatch.setattr(compute, "free_cuda_memory", lambda: freed.append(True))
        mgr = make_manager(config)
        calls, notes = [], []

        def job(device):
            calls.append(device)
            if device == "cuda":
                raise OutOfMemoryError("CUDA out of memory")
            return "audio-from-" + device

        assert mgr.run_with_fallback(job, on_fallback=notes.append) == "audio-from-cpu"
        assert calls == ["cuda", "cpu"] and freed == [True] and notes

    def test_non_oom_errors_are_not_swallowed(self, config):
        mgr = make_manager(config)
        with pytest.raises(ValueError):
            mgr.run_with_fallback(lambda d: (_ for _ in ()).throw(ValueError("bad")))

    def test_fallback_can_be_disabled(self, config):
        config.set("compute.auto_cpu_fallback", False)
        mgr = make_manager(config)
        with pytest.raises(OutOfMemoryError):
            mgr.run_with_fallback(lambda d: (_ for _ in ()).throw(OutOfMemoryError("CUDA out of memory")))

    def test_batch_keeps_progress_and_continues_on_cpu(self, config, monkeypatch):
        from app import compute

        monkeypatch.setattr(compute, "free_cuda_memory", lambda: None)
        mgr = make_manager(config)
        notes = []

        def gpu_stage(x, device):
            if device == "cuda" and x == 3:
                raise OutOfMemoryError("CUDA out of memory")
            return (x, device)

        pipe = compute.HybridPipeline(mgr, cpu_workers=2, on_fallback=notes.append)
        res = pipe.run(range(6), lambda x: x, gpu_stage)
        assert res == [(0, "cuda"), (1, "cuda"), (2, "cuda"), (3, "cpu"), (4, "cpu"), (5, "cpu")]
        assert pipe.fell_back and len(notes) == 1

    def test_engine_oom_restarts_on_cpu_with_banner(self, qapp, config):
        from app.backend import BackendSupervisor

        mgr = make_manager(config)
        sup = BackendSupervisor(config, mgr)
        sup.plan = mgr.plan()
        assert sup.plan.device == "cuda"
        banners, restarts = [], []
        sup.oom_fallback.connect(banners.append)
        sup.restart = lambda reason="": restarts.append(reason)
        sup.handle_line("RuntimeError: CUDA out of memory. Tried to allocate 1.50 GiB")
        sup.handle_line("RuntimeError: CUDA out of memory again")  # handled once
        deadline = time.time() + 3
        while not restarts and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.05)
        assert len(banners) == 1 and len(restarts) == 1
        plan = mgr.plan()
        assert plan.device == "cpu" and plan.badge == "CPU"
        assert mgr.backend_env(plan)["CUDA_VISIBLE_DEVICES"] == ""

    @staticmethod
    def _fake_engine(engines_delay: float, engines_status: int):
        """Loopback HTTP stub: /health is instant, /engines is slow (like a cold scan)."""
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/engines":
                    time.sleep(engines_delay)
                    code = engines_status
                else:
                    code = 200
                self.send_response(code)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv

    @pytest.mark.parametrize("status", [200, 500])
    def test_workspace_waits_for_engine_scan(self, qapp, config, status):
        """Ready fires only after the first /engines scan, and even if it errors."""
        from app.backend import BackendSupervisor

        srv = self._fake_engine(1.5, status)
        try:
            mgr = make_manager(config)
            sup = BackendSupervisor(config, mgr)
            sup.plan = mgr.plan()
            sup.base_url = f"http://127.0.0.1:{srv.server_address[1]}"
            states, texts, ready = [], [], []
            sup.state_changed.connect(states.append)
            sup.status_text.connect(texts.append)
            sup.ready.connect(lambda url: ready.append(time.monotonic()))
            sup.state = "starting"
            sup._deadline = time.monotonic() + 30
            t0 = time.monotonic()
            sup._poll_health()
            while not ready and time.monotonic() - t0 < 15:
                qapp.processEvents()
                time.sleep(0.02)
            assert ready, states
            assert ready[0] - t0 >= 1.4  # waited for the scan, not just /health
            assert states == ["warming", "ready"] and sup.state == "ready"
            assert any("Checking speech engines" in t for t in texts)
            sup.stop()
            sup.deleteLater()
            qapp.processEvents()
        finally:
            srv.shutdown()

    def test_launcher_preselects_bundled_models_only_when_unset(self, tmp_path, monkeypatch):
        from app.backend_launcher import seed_prefs

        monkeypatch.delenv("ASR_MODEL_FASTER", raising=False)
        hub, data = tmp_path / "hub", tmp_path / "data"
        repo = "org/model-ct2"
        defaults = {"asr_model_faster": repo}
        assert seed_prefs(data, hub, defaults) == []  # model not bundled: leave upstream default
        (hub / "models--org--model-ct2" / "snapshots" / "abc").mkdir(parents=True)
        (hub / "models--org--model-ct2" / "snapshots" / "abc" / "model.bin").write_bytes(b"x")
        assert seed_prefs(data, hub, defaults) == ["asr_model_faster"]
        assert json.loads((data / "prefs.json").read_text())["asr_model_faster"] == repo
        (data / "prefs.json").write_text(json.dumps({"asr_model_faster": "user/choice", "x": 1}))
        assert seed_prefs(data, hub, defaults) == []  # a user's choice is never overwritten
        assert json.loads((data / "prefs.json").read_text()) == {"asr_model_faster": "user/choice", "x": 1}
        (data / "prefs.json").write_text("{broken")
        assert seed_prefs(data, hub, defaults) == []  # unreadable prefs are left alone
        assert (data / "prefs.json").read_text() == "{broken"

        from app.backend_launcher import seed_env

        env = {}
        assert seed_env(env, hub, {"ASR_MODEL_WHISPERX": repo, "OTHER": "org/absent"}) == ["ASR_MODEL_WHISPERX"]
        assert env == {"ASR_MODEL_WHISPERX": repo}
        env = {"ASR_MODEL_WHISPERX": "large-v2"}
        assert seed_env(env, hub, {"ASR_MODEL_WHISPERX": repo}) == []  # an explicit pin wins
        assert env["ASR_MODEL_WHISPERX"] == "large-v2"

    def test_main_window_shows_preparing_screen(self, qapp, config):
        win, _mgr, _sup = make_window(qapp, config)
        win._on_state("warming")
        assert win.stack.currentIndex() == 0
        assert "Preparing speech engines" in win.loading_title.text()
        win.close()

    def test_main_window_shows_banner(self, qapp, config):
        win, _m, sup = make_window(qapp, config)
        win.show()
        sup.oom_fallback.emit("GPU memory ran out.")
        assert win.banner.isVisible() and "GPU memory" in win.banner_text.text()
        win.close()

    def test_compute_plans(self, config):
        assert make_manager(config, gpus=()).plan().device == "cpu"
        small = make_manager(config, gpus=(FakeGpu(total_mb=2048),)).plan()
        assert small.device == "cpu" and "2048" in small.reason
        assert make_manager(config, gpus=(FakeGpu(total_mb=8192),)).plan().device == "cuda"
        config.set("compute.mode", "hybrid")
        p = make_manager(config).plan()
        assert p.hybrid and p.badge == "Hybrid"
        config.set("compute.mode", "gpu")
        config.set("compute.precision", "bf16")
        p = make_manager(config).plan()
        assert (p.device, p.hybrid, p.precision) == ("cuda", False, "bf16")
        config.set("compute.mode", "cpu")
        p = make_manager(config).plan()
        assert p.device == "cpu" and p.precision == "fp32"


# ======================================================================
# 6. help & about
# ======================================================================
class TestHelpAbout:
    def test_help_search_and_highlight(self, qapp, config):
        from app.help_dialog import HelpDialog

        h = HelpDialog(config)
        assert h.toc.count() >= 8
        h.search_box.setText("CUDA driver")
        h.refresh()
        first = h.toc.item(0).data(256)
        assert first == "04-cuda-troubleshooting"
        assert h.highlight("CUDA") > 0
        h.search_box.setText("zzzz-not-there")
        h.refresh()
        assert h.toc.count() == 0

    def test_shortcuts_documented(self):
        from app.help_dialog import load_pages

        text = next(p.markdown for p in load_pages() if p.key == "07-shortcuts")
        for key in ("F1", "Ctrl+,", "Ctrl+Shift+L"):
            assert key in text

    def test_about_contents(self, qapp, config):
        from PySide6.QtWidgets import QLabel, QTextBrowser

        from app.about_dialog import AboutDialog
        from app.version import __version__

        dlg = AboutDialog(make_manager(config))
        title = dlg.findChild(QLabel, "AboutTitle").text()
        assert "hamvu3ini@gmail.com" in title and __version__ in title and "VU3INI YourVoice" in title
        credits = dlg.findChild(QTextBrowser, "Credits").toPlainText()
        assert "VoiceStudio" in credits and "PyTorch" in credits and "FFmpeg" in credits
        assert not dlg.findChild(QLabel, "Logo").pixmap().isNull()

    def test_shortcuts_registered(self, qapp, config):
        win, _m, _s = make_window(qapp, config)
        shortcuts = {a.shortcut().toString() for a in win.findChildren(type(win.menuBar().actions()[0]))}
        for key in ("F1", "Ctrl+,", "Ctrl+Shift+L", "Ctrl+T", "Ctrl+Q"):
            assert key in shortcuts, key
        win.close()


# ======================================================================
# 7. packaging verification
# ======================================================================
class TestPackaging:
    def test_version_bump(self):
        from bump_version import bump

        assert bump("1.0.0", "patch") == "1.0.1"
        assert bump("1.0.9", "minor") == "1.1.0"
        assert bump("1.4.2", "major") == "2.0.0"
        with pytest.raises(ValueError):
            bump("1.0", "patch")

    def test_update_version_compare(self):
        from app.updates import is_newer

        assert is_newer("1.0.1", "1.0.0") and not is_newer("1.0.0", "1.0.0") and is_newer("2.0.0", "1.9.9")

    def test_verify_detects_incomplete_payload(self, tmp_path):
        from verify_before_zip import verify_payload

        (tmp_path / "app").mkdir()
        rep = verify_payload(tmp_path)
        assert not rep.ok
        assert any("runtime" in f.lower() for f in rep.failed)

    def test_model_manifest_verification(self, tmp_path):
        from app.models import verify_bundled, write_manifest

        hub = tmp_path / "hub" / "models--a--b" / "snapshots" / "x"
        hub.mkdir(parents=True)
        (hub / "model.safetensors").write_bytes(os.urandom(2 * 2**20))
        write_manifest(tmp_path)
        assert verify_bundled(tmp_path).passed
        with open(hub / "model.safetensors", "r+b") as fh:
            fh.write(b"corrupt")
        rep = verify_bundled(tmp_path)
        assert not rep.passed and rep.mismatched

    def test_installer_and_zip_verification(self, tmp_path, monkeypatch):
        import make_zip
        import verify_before_zip as v

        dist = tmp_path / "dist"
        dist.mkdir()
        setup = dist / v.setup_name()
        setup.write_bytes(b"MZ" + os.urandom(200_000))
        (dist / f"{setup.stem}-1.bin").write_bytes(os.urandom(300_000))
        assert v.verify_installer(dist, min_total_bytes=400_000).ok
        assert not v.verify_installer(dist).ok  # a real build must carry GBs of payload
        monkeypatch.setattr("sys.argv", ["make_zip.py", "--dist", str(dist)])
        assert make_zip.main() == 0
        rep = v.verify_zip(dist)
        assert rep.ok, rep.failed
        assert (dist / (v.zip_name() + ".sha256")).exists()

    def test_installer_script_requirements(self):
        root = Path(__file__).resolve().parent.parent
        iss = (root / "installer" / "VU3INI_YourVoice.iss").read_text(encoding="utf-8")
        for needle in ("LicenseFile=TERMS.txt", "WizardSmallImageFile=", "WizardImageFile=", "{autodesktop}",
                       "{group}", "Uninstall", "runhidden", "pythonw.exe", "OutputBaseFilename=VU3INI_YourVoice_Setup_v",
                       "DiskSpanning=yes", "PrivilegesRequired=lowest"):
            assert needle in iss, needle
        bat = (root / "build_release.bat").read_text(encoding="utf-8")
        for needle in ("vendor.py", "pytest", "verify_before_zip.py payload", "ISCC", "make_zip.py", "bump_version.py"):
            assert needle in bat, needle

    def test_assets_present(self):
        from app import paths

        for f in ("logo.png", "logo_round.png", "app.ico"):
            assert paths.asset(f).exists(), f


# ======================================================================
# 8. end-to-end on the real engine (release builds: VU3INI_E2E=1)
# ======================================================================
@pytest.mark.skipif(not E2E, reason="set VU3INI_E2E=1 and VU3INI_PAYLOAD to run against the bundled engine")
class TestEndToEnd:
    @pytest.fixture(scope="class")
    @classmethod
    def engine(cls, qapp, tmp_path_factory):
        from PySide6.QtCore import QEventLoop, QTimer

        from app import netguard
        from app.backend import BackendSupervisor
        from app.compute import ComputeManager
        from app.config import Config

        base = tmp_path_factory.mktemp("e2e")
        os.environ["VU3INI_APPDATA"] = str(base / "roaming")
        os.environ["VU3INI_LOCALDATA"] = str(base / "local")
        cfg = Config()
        cfg.set("network.offline_strict", True)
        sup = BackendSupervisor(cfg, ComputeManager(cfg))
        loop, result = QEventLoop(), {}
        sup.ready.connect(lambda url: (result.setdefault("url", url), loop.quit()))
        sup.failed.connect(lambda why: (result.setdefault("error", why), loop.quit()))
        QTimer.singleShot(600_000, loop.quit)
        netguard.install()  # the test process itself is offline too
        sup.start()
        loop.exec()
        if "url" in result:
            # Throwaway test data folder only: accept the model licence so the
            # pipeline can run. Real users accept it themselves in the workspace.
            from app import engine_client

            try:
                engine_client.speech(result["url"], "Licence check.", base / "probe.wav")
            except engine_client.EngineError as exc:
                for m in engine_client.licence_required(exc):
                    engine_client.accept_licence(result["url"], m["repo_id"], m["fingerprint"])
        yield sup, result, cfg, base
        sup.stop()
        netguard.uninstall()

    def test_engine_starts_offline(self, engine):
        sup, result, _cfg, _base = engine
        assert "url" in result, result.get("error")
        from app import engine_client

        assert engine_client.health(result["url"])

    def test_ctranslate2_asr_engines_available(self, engine):
        """faster-whisper / WhisperX need the bundled cuDNN 8 side-load."""
        import urllib.request

        _sup, result, _cfg, _base = engine
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(result["url"] + "/engines/asr", timeout=300) as r:
            backends = json.loads(r.read().decode("utf-8"))["backends"]
        by_id = {b.get("id"): b for b in backends}
        for engine_id in ("faster-whisper", "whisperx"):
            assert by_id.get(engine_id, {}).get("available") is True, by_id.get(engine_id)

    def test_text_to_speech(self, engine):
        from app import engine_client

        _sup, result, _cfg, base = engine
        out = engine_client.speech(result["url"], "Hello from VU3INI YourVoice. This is a transcription test.", base / "tts.wav")
        data = out.read_bytes()
        assert data[:4] == b"RIFF" and len(data) > 24_000

    def test_transcription_and_export(self, engine):
        from app import engine_client, transcripts

        _sup, result, cfg, base = engine
        wav = base / "tts.wav"
        if not wav.exists():
            engine_client.speech(result["url"], "Hello from VU3INI YourVoice. This is a transcription test.", wav)
        res = engine_client.transcribe(result["url"], wav, "en")
        segs = transcripts.read_json(res) or [transcripts.Segment(0, 0, res.get("text", ""))]
        assert " ".join(s.text for s in segs).strip(), res
        files = transcripts.export(segs, ["srt", "txt", "json"], base / "out", "e2e", cfg.get("output.timestamp_format"))
        assert len(files) == 3

    def test_hybrid_batch_on_engine(self, engine):
        from app import engine_client, transcripts
        from app.compute import HybridPipeline
        from app.tools_dialog import preprocess

        sup, result, _cfg, base = engine
        wav = base / "tts.wav"
        srcs = [wav, wav]
        pipe = HybridPipeline(sup.manager, cpu_workers=2)
        out = pipe.run(srcs, lambda s: preprocess(s, 16000, 0.0, base),
                       lambda w, dev: transcripts.read_json(engine_client.transcribe(result["url"], w, "en")))
        assert len(out) == 2
