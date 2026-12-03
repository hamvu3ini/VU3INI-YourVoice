"""Tools: Batch Transcribe (hybrid CPU + GPU) and Transcript Export."""
from __future__ import annotations

import os
import subprocess
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QTabWidget, QVBoxLayout, QWidget,
)

from . import engine_client, paths, transcripts, workers
from .compute import HybridPipeline

AUDIO_FILTER = "Audio / video (*.wav *.mp3 *.flac *.m4a *.ogg *.opus *.aac *.mp4 *.mkv *.mov *.webm);;All files (*)"
CREATE_NO_WINDOW = 0x08000000


def ffmpeg_exe() -> str:
    exe = paths.ffmpeg_dir() / "ffmpeg.exe"
    return str(exe) if exe.exists() else "ffmpeg"


def preprocess(src: Path, rate: int, denoise: float, workdir: Path) -> Path:
    """CPU stage: decode any media to mono WAV at `rate`, optional FFT denoise."""
    dst = workdir / f"{src.stem}_{os.getpid()}_{threading.get_ident()}.wav"
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", str(rate)]
    if denoise > 0:
        cmd += ["-af", f"afftdn=nr={max(1.0, min(97.0, denoise * 30)):.1f}"]
    cmd.append(str(dst))
    flags = CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.run(cmd, capture_output=True, text=True, creationflags=flags)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg could not read {src.name}: {proc.stderr.strip()[:300]}")
    return dst


class _Bridge(QObject):
    need_cpu_engine = Signal()


class ToolsDialog(QDialog):
    def __init__(self, config, manager, supervisor, banner, parent=None):
        super().__init__(parent)
        self.config = config
        self.manager = manager
        self.supervisor = supervisor
        self.banner = banner
        self.setWindowTitle("Tools")
        self.setMinimumSize(720, 520)
        self.bridge = _Bridge()
        self.bridge.need_cpu_engine.connect(self._switch_engine_to_cpu, Qt.QueuedConnection)
        self._engine_ready = threading.Event()
        supervisor.ready.connect(lambda _u: self._engine_ready.set())
        tabs = QTabWidget()
        tabs.addTab(self._batch_tab(), "Batch Transcribe")
        tabs.addTab(self._export_tab(), "Transcript Export")
        lay = QVBoxLayout(self)
        lay.addWidget(tabs)

    def editor_font(self) -> QFont:
        return QFont(self.config.get("appearance.editor_font_family"), self.config.get("appearance.editor_font_size"))

    # ------------------------------------------------------------ batch
    def _batch_tab(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(QLabel("Transcribe many files at once. Files are decoded and cleaned on CPU threads while the "
                           "engine transcribes the previous file on the GPU. Results use your Output & Timestamps settings."))
        self.files = QListWidget()
        v.addWidget(self.files, 1)
        row = QHBoxLayout()
        add = QPushButton("Add files…")
        clear = QPushButton("Clear")
        self.run_btn = QPushButton("Transcribe")
        self.run_btn.setObjectName("Primary")
        open_out = QPushButton("Open output folder")
        add.clicked.connect(self._add_files)
        clear.clicked.connect(self.files.clear)
        self.run_btn.clicked.connect(self._run_batch)
        open_out.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.config.output_dir()))))
        for b in (add, clear):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(open_out)
        row.addWidget(self.run_btn)
        v.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setValue(0)
        v.addWidget(self.progress)
        self.batch_log = QPlainTextEdit(readOnly=True)
        self.batch_log.setFont(self.editor_font())
        self.batch_log.setMaximumHeight(140)
        v.addWidget(self.batch_log)
        return page

    def _add_files(self) -> None:
        start = self.config.get("output.input_dir") or str(Path.home())
        names, _ = QFileDialog.getOpenFileNames(self, "Choose audio or video files", start, AUDIO_FILTER)
        for n in names:
            self.files.addItem(n)

    def _speakers(self) -> int | None:
        c = self.config
        if c.get("audio.speakers_mode") == "fixed" and c.get("audio.min_speakers") == c.get("audio.max_speakers"):
            return int(c.get("audio.min_speakers"))
        return None  # the engine auto-detects

    def _switch_engine_to_cpu(self) -> None:
        if self.supervisor.plan and self.supervisor.plan.device == "cuda":
            self._engine_ready.clear()
            self.manager.force_cpu("Switched to CPU after the GPU ran out of memory")
            self.supervisor.restart("Restarting the engine on the CPU…")
        elif self.supervisor.state == "ready":
            self._engine_ready.set()  # already on the CPU and serving
        # otherwise a restart is in flight; supervisor.ready sets the event

    def _run_batch(self) -> None:
        items = [Path(self.files.item(i).text()) for i in range(self.files.count())]
        if not items:
            QMessageBox.information(self, "Batch Transcribe", "Add at least one file.")
            return
        if self.supervisor.state != "ready":
            QMessageBox.warning(self, "Batch Transcribe", "The voice engine is not ready yet.")
            return
        c = self.config
        base_url = self.supervisor.base_url
        out_dir = c.output_dir()
        formats = [f for f in c.get("output.formats") if f in ("txt", "srt", "vtt", "json", "docx")] or ["txt"]
        ts_fmt = c.get("output.timestamp_format")
        template = c.get("output.name_template")
        rate, denoise = int(c.get("audio.sample_rate")), float(c.get("audio.vad_sensitivity"))
        language, speakers = c.get("audio.input_language"), self._speakers()
        self.run_btn.setEnabled(False)
        self.progress.setValue(0)

        def job(report):
            tmp = Path(tempfile.mkdtemp(prefix="vu3ini_"))

            def cpu_stage(src: Path):
                report(f"Preparing {src.name} (CPU)")
                return src, preprocess(src, rate, denoise, tmp)

            def gpu_stage(prepared, device):
                src, wav = prepared
                if device == "cpu" and self.supervisor.plan and self.supervisor.plan.device == "cuda":
                    report("GPU memory full: moving the engine to the CPU and retrying…")
                    self.bridge.need_cpu_engine.emit()
                    if not self._engine_ready.wait(timeout=600):
                        raise RuntimeError("The engine did not restart on the CPU in time.")
                report(f"Transcribing {src.name} ({device.upper()})")
                url = self.supervisor.base_url or base_url
                result = engine_client.transcribe(url, wav, language, speakers)
                segs = transcripts.read_json(result)
                if not segs and result.get("text"):
                    segs = [transcripts.Segment(0.0, 0.0, result["text"].strip())]
                name = transcripts.render_name(template, src)
                written = transcripts.export(segs, formats, out_dir, name, ts_fmt)
                wav.unlink(missing_ok=True)
                return written

            pipe = HybridPipeline(self.manager, on_fallback=report)
            try:
                return pipe.run(items, cpu_stage, gpu_stage,
                                progress=lambda d, n: report(f"@progress {int(d * 100 / n)}"))
            finally:
                for f in tmp.glob("*"):
                    f.unlink(missing_ok=True)
                tmp.rmdir()

        def on_progress(msg: str):
            if msg.startswith("@progress "):
                self.progress.setValue(int(msg.split()[1]))
            else:
                self.batch_log.appendPlainText(msg)
                if "GPU memory" in msg:
                    self.banner(msg)

        def on_done(results):
            self.run_btn.setEnabled(True)
            files = [str(p) for group in results for p in group]
            self.batch_log.appendPlainText(f"Done. {len(files)} files written to {out_dir}")

        def on_error(err: str):
            self.run_btn.setEnabled(True)
            self.batch_log.appendPlainText(f"Stopped: {err.splitlines()[0]}")

        workers.start(job, on_done, on_error, on_progress)

    # ------------------------------------------------------------ export
    def _export_tab(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addWidget(QLabel("Open a transcript or subtitle file saved from the workspace (.srt, .vtt or .json) and "
                           "export it in your formats with your timestamp style."))
        row = QHBoxLayout()
        open_btn = QPushButton("Open transcript…")
        self.export_btn = QPushButton("Export")
        self.export_btn.setObjectName("Primary")
        self.export_btn.setEnabled(False)
        open_btn.clicked.connect(self._open_transcript)
        self.export_btn.clicked.connect(self._export)
        row.addWidget(open_btn)
        row.addStretch(1)
        row.addWidget(self.export_btn)
        v.addLayout(row)
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setFont(self.editor_font())
        v.addWidget(self.preview, 1)
        self.export_status = QLabel("")
        v.addWidget(self.export_status)
        self._segs: list[transcripts.Segment] = []
        self._src: Path | None = None
        return page

    def _open_transcript(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Open transcript", str(self.config.output_dir()),
                                              "Transcripts (*.srt *.vtt *.json);;All files (*)")
        if not name:
            return
        try:
            self._segs = transcripts.read_file(name)
        except Exception as exc:
            QMessageBox.warning(self, "Transcript", f"Could not read this file:\n{exc}")
            return
        self._src = Path(name)
        self.preview.setPlainText(transcripts.to_txt(self._segs, self.config.get("output.timestamp_format")))
        self.export_btn.setEnabled(bool(self._segs))
        self.export_status.setText(f"{len(self._segs)} segments")

    def _export(self) -> None:
        c = self.config
        formats = [f for f in c.get("output.formats") if f in ("txt", "srt", "vtt", "json", "docx")] or ["txt"]
        name = transcripts.render_name(c.get("output.name_template"), self._src)
        written = transcripts.export(self._segs, formats, c.output_dir(), name, c.get("output.timestamp_format"))
        self.export_status.setText("Saved: " + ", ".join(p.name for p in written) + f" in {c.output_dir()}")
