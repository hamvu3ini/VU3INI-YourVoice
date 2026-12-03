"""Settings / Preferences (Ctrl+,), persisted to %APPDATA%\\VU3INI_YourVoice\\config.json."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog,
    QFontComboBox, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget,
)

from . import config as cfg
from . import models, netguard, workers
from .compute import ComputeManager

LANGUAGES = [
    ("auto", "Auto-detect"), ("en", "English"), ("hi", "Hindi"), ("as", "Assamese"), ("bn", "Bengali"),
    ("ta", "Tamil"), ("te", "Telugu"), ("mr", "Marathi"), ("gu", "Gujarati"), ("kn", "Kannada"),
    ("ml", "Malayalam"), ("pa", "Punjabi"), ("or", "Odia"), ("ur", "Urdu"), ("ne", "Nepali"),
    ("zh", "Chinese"), ("ja", "Japanese"), ("ko", "Korean"), ("ar", "Arabic"), ("fa", "Persian"),
    ("ru", "Russian"), ("uk", "Ukrainian"), ("de", "German"), ("fr", "French"), ("es", "Spanish"),
    ("pt", "Portuguese"), ("it", "Italian"), ("nl", "Dutch"), ("pl", "Polish"), ("tr", "Turkish"),
    ("vi", "Vietnamese"), ("th", "Thai"), ("id", "Indonesian"), ("ms", "Malay"), ("fil", "Filipino"),
    ("sw", "Swahili"), ("he", "Hebrew"), ("el", "Greek"), ("sv", "Swedish"), ("no", "Norwegian"),
    ("da", "Danish"), ("fi", "Finnish"), ("cs", "Czech"), ("ro", "Romanian"), ("hu", "Hungarian"),
]

# Keys whose change needs an engine restart to take effect.
RESTART_KEYS = ("compute.", "models.model_dir", "network.offline_strict")


def _combo(items, current) -> QComboBox:
    c = QComboBox()
    for value, label in items:
        c.addItem(label, value)
    i = c.findData(current)
    c.setCurrentIndex(max(0, i))
    return c


def _path_row(edit: QLineEdit, parent: QWidget, title: str) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(edit, 1)
    b = QPushButton("Browse…")
    b.clicked.connect(lambda: (d := QFileDialog.getExistingDirectory(parent, title, edit.text())) and edit.setText(d))
    h.addWidget(b)
    return w


class SettingsDialog(QDialog):
    applied = Signal(set)  # changed dotted keys

    def __init__(self, config: cfg.Config, manager: ComputeManager, parent=None):
        super().__init__(parent)
        self.config = config
        self.manager = manager
        self.setWindowTitle("Settings")
        self.setMinimumSize(860, 560)
        self.tabs = QTabWidget()
        self.w: dict[str, QWidget] = {}
        self.tabs.addTab(self._models_tab(), "Models")
        self.tabs.addTab(self._compute_tab(), "Compute && Performance")
        self.tabs.addTab(self._audio_tab(), "Audio && Language")
        self.tabs.addTab(self._output_tab(), "Output && Timestamps")
        self.tabs.addTab(self._appearance_tab(), "Appearance && Fonts")
        self.tabs.addTab(self._network_tab(), "Updates && Network")

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Apply | QDialogButtonBox.RestoreDefaults)
        buttons.button(QDialogButtonBox.Ok).setObjectName("Primary")
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self.apply)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore_tab_defaults)
        lay = QVBoxLayout(self)
        lay.addWidget(self.tabs)
        note = QLabel(f"Saved to {config.path}")
        note.setStyleSheet("font-size: 8pt;")
        note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay.addWidget(note)
        lay.addWidget(buttons)

    # ------------------------------------------------------------ tabs
    def _models_tab(self) -> QWidget:
        c = self.config
        page = QWidget()
        form = QFormLayout(page)
        mdir = c.model_dir()
        repos = models.installed_repos(mdir)
        tts = QComboBox()
        tts.setEditable(True)
        tts.addItems(sorted(set(repos + [c.get("models.active_tts")])))
        tts.setCurrentText(c.get("models.active_tts"))
        asr = QComboBox()
        asr.setEditable(True)
        asr.addItems(sorted(set(repos + [c.get("models.active_asr")])))
        asr.setCurrentText(c.get("models.active_asr"))
        self.w["models.active_tts"] = tts
        self.w["models.active_asr"] = asr
        mdir_edit = QLineEdit(c.get("models.model_dir"))
        mdir_edit.setPlaceholderText(f"Bundled: {mdir}")
        self.w["models.model_dir"] = mdir_edit
        verify = QCheckBox("Verify bundled model files (SHA-256) at every start")
        verify.setChecked(c.get("models.verify_on_start"))
        self.w["models.verify_on_start"] = verify
        form.addRow("Default speech model", tts)
        form.addRow("Default transcription model", asr)
        form.addRow("Model folder", _path_row(mdir_edit, self, "Choose model folder"))
        form.addRow("", verify)
        installed = QListWidget()
        installed.setMaximumHeight(110)
        for r in repos or ["(no models found in this folder)"]:
            installed.addItem(r)
        form.addRow("Installed models", installed)
        row = QHBoxLayout()
        vb = QPushButton("Verify bundled models now")
        db = QPushButton("Download a model…")
        vb.clicked.connect(self._verify_models)
        db.clicked.connect(self._download_model)
        row.addWidget(vb)
        row.addWidget(db)
        row.addStretch(1)
        form.addRow("", row)
        self.models_status = QLabel("Engines and voices are managed in the workspace's Models page too.")
        self.models_status.setWordWrap(True)
        form.addRow("", self.models_status)
        return page

    def _compute_tab(self) -> QWidget:
        c = self.config
        page = QWidget()
        form = QFormLayout(page)
        prof = self.manager.profile()
        mode = _combo([("auto", "Auto (recommended)"), ("gpu", "NVIDIA GPU only (CUDA)"),
                       ("cpu", "CPU only"), ("hybrid", "Hybrid (CPU + NVIDIA GPU)")], c.get("compute.mode"))
        gpu = QComboBox()
        for g in prof.gpus:
            gpu.addItem(f"{g.index}: {g.name} ({g.total_mb} MB)", g.index)
        if not prof.gpus:
            gpu.addItem("No NVIDIA GPU detected", 0)
            gpu.setEnabled(False)
        gpu.setCurrentIndex(max(0, gpu.findData(c.get("compute.gpu_index"))))
        threads = QSpinBox()
        threads.setRange(0, prof.logical_cores)
        threads.setSpecialValueText(f"Auto ({prof.physical_cores})")
        threads.setValue(c.get("compute.cpu_threads"))
        batch = QSpinBox()
        batch.setRange(1, 64)
        batch.setValue(c.get("compute.batch_size"))
        prec = _combo([("fp16", "FP16 (fast, NVIDIA)"), ("bf16", "BF16 (RTX 30xx and newer)"),
                       ("fp32", "FP32 (most compatible)"), ("int8", "INT8 (quantised engines)")], c.get("compute.precision"))
        fb = QCheckBox("If the GPU runs out of memory, continue on the CPU automatically")
        fb.setChecked(c.get("compute.auto_cpu_fallback"))
        for k, wdg in (("compute.mode", mode), ("compute.gpu_index", gpu), ("compute.cpu_threads", threads),
                       ("compute.batch_size", batch), ("compute.precision", prec), ("compute.auto_cpu_fallback", fb)):
            self.w[k] = wdg
        form.addRow("Device mode", mode)
        form.addRow("GPU", gpu)
        form.addRow("CPU threads", threads)
        form.addRow("Batch size", batch)
        form.addRow("Precision", prec)
        form.addRow("", fb)
        hw = QLabel(
            f"<b>This computer:</b> {prof.cpu_name} · {prof.physical_cores} cores / {prof.logical_cores} threads · "
            f"{prof.ram_total_gb} GB RAM"
            + "".join(f"<br>GPU {g.index}: {g.name} · {g.total_mb} MB VRAM · driver {g.driver}" for g in prof.gpus)
            + f"<br><b>Current plan:</b> {self.manager.plan().reason}"
        )
        hw.setWordWrap(True)
        form.addRow(hw)
        tip = QLabel("Hybrid keeps neural inference on the GPU while decoding, resampling, voice-activity "
                     "detection, chunking and diarization run on CPU threads at the same time. "
                     "Changes restart the voice engine.")
        tip.setWordWrap(True)
        form.addRow(tip)
        return page

    def _audio_tab(self) -> QWidget:
        c = self.config
        page = QWidget()
        form = QFormLayout(page)
        lin = _combo(LANGUAGES, c.get("audio.input_language"))
        lout = _combo(LANGUAGES[1:], c.get("audio.output_language"))
        smode = _combo([("auto", "Auto-detect"), ("fixed", "Fixed range")], c.get("audio.speakers_mode"))
        smin, smax = QSpinBox(), QSpinBox()
        smin.setRange(1, 20)
        smax.setRange(1, 20)
        smin.setValue(c.get("audio.min_speakers"))
        smax.setValue(c.get("audio.max_speakers"))
        rate = _combo([(16000, "16 kHz"), (22050, "22.05 kHz"), (24000, "24 kHz"), (44100, "44.1 kHz"), (48000, "48 kHz")],
                      c.get("audio.sample_rate"))
        vad = QDoubleSpinBox()
        vad.setRange(0.0, 1.0)
        vad.setSingleStep(0.05)
        vad.setValue(c.get("audio.vad_sensitivity"))
        for k, wdg in (("audio.input_language", lin), ("audio.output_language", lout), ("audio.speakers_mode", smode),
                       ("audio.min_speakers", smin), ("audio.max_speakers", smax), ("audio.sample_rate", rate),
                       ("audio.vad_sensitivity", vad)):
            self.w[k] = wdg
        sp = QHBoxLayout()
        sp.addWidget(smode)
        sp.addWidget(QLabel("min"))
        sp.addWidget(smin)
        sp.addWidget(QLabel("max"))
        sp.addWidget(smax)
        smode.currentIndexChanged.connect(lambda: [x.setEnabled(smode.currentData() == "fixed") for x in (smin, smax)])
        [x.setEnabled(smode.currentData() == "fixed") for x in (smin, smax)]
        form.addRow("Input language", lin)
        form.addRow("Output / dubbing language", lout)
        form.addRow("Speaker count", sp)
        form.addRow("Sample rate", rate)
        form.addRow("Noise / VAD sensitivity", vad)
        note = QLabel("Used by Tools › Batch Transcribe: the CPU stage resamples to this rate and applies "
                      "noise reduction at this strength (0 = off); language and speakers go to the engine. "
                      "Jobs started inside the VoiceStudio workspace use that page's own controls.")
        note.setWordWrap(True)
        form.addRow(note)
        return page

    def _output_tab(self) -> QWidget:
        c = self.config
        page = QWidget()
        form = QFormLayout(page)
        fmts = QListWidget()
        fmts.setMaximumHeight(140)
        for f in cfg.OUTPUT_FORMATS:
            it = QListWidgetItem(f".{f}")
            it.setData(Qt.UserRole, f)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if f in c.get("output.formats") else Qt.Unchecked)
            fmts.addItem(it)
        ts = _combo([(f, f if f != "disabled" else "Disabled") for f in cfg.TIMESTAMP_FORMATS], c.get("output.timestamp_format"))
        indir, outdir = QLineEdit(c.get("output.input_dir")), QLineEdit(c.get("output.output_dir"))
        outdir.setPlaceholderText(str(c.output_dir()))
        tmpl = QLineEdit(c.get("output.name_template"))
        tmpl.setToolTip("Fields: {stem} source file name, {date} YYYY-MM-DD, {time} HHMMSS")
        for k, wdg in (("output.formats", fmts), ("output.timestamp_format", ts), ("output.input_dir", indir),
                       ("output.output_dir", outdir), ("output.name_template", tmpl)):
            self.w[k] = wdg
        form.addRow("Output formats", fmts)
        form.addRow("Timestamp format", ts)
        form.addRow("Default input folder", _path_row(indir, self, "Default input folder"))
        form.addRow("Default output folder", _path_row(outdir, self, "Default output folder"))
        form.addRow("File name template", tmpl)
        return page

    def _appearance_tab(self) -> QWidget:
        c = self.config
        page = QWidget()
        form = QFormLayout(page)
        th = _combo([("light", "Light"), ("dark", "Dark"), ("system", "Follow Windows")], c.get("appearance.theme"))
        uif = QFontComboBox()
        uif.setCurrentFont(QFont(c.get("appearance.ui_font_family")))
        uis = QSpinBox()
        uis.setRange(7, 24)
        uis.setValue(c.get("appearance.ui_font_size"))
        edf = QFontComboBox()
        edf.setCurrentFont(QFont(c.get("appearance.editor_font_family")))
        eds = QSpinBox()
        eds.setRange(7, 32)
        eds.setValue(c.get("appearance.editor_font_size"))
        terms = QCheckBox("Show the Terms of Use on every start")
        terms.setChecked(c.get("appearance.always_show_terms"))
        for k, wdg in (("appearance.theme", th), ("appearance.ui_font_family", uif), ("appearance.ui_font_size", uis),
                       ("appearance.editor_font_family", edf), ("appearance.editor_font_size", eds),
                       ("appearance.always_show_terms", terms)):
            self.w[k] = wdg
        reset = QPushButton("Reset splash screen (ask for the Terms again next start)")
        reset.clicked.connect(self._reset_splash)
        form.addRow("Theme", th)
        form.addRow("Interface font", uif)
        form.addRow("Interface font size", uis)
        form.addRow("Transcript / editor font", edf)
        form.addRow("Transcript / editor font size", eds)
        form.addRow("", terms)
        form.addRow("", reset)
        return page

    def _network_tab(self) -> QWidget:
        c = self.config
        page = QWidget()
        form = QFormLayout(page)
        strict = QCheckBox("Offline-strict mode: block every outbound connection")
        strict.setChecked(c.get("network.offline_strict"))
        upd = QCheckBox("Check for updates at start")
        upd.setChecked(c.get("network.check_updates"))
        dl = QCheckBox("Allow model downloads")
        dl.setChecked(c.get("network.allow_model_downloads"))
        feed = QLineEdit(c.get("network.update_feed_url"))
        feed.setPlaceholderText("https://example.com/vu3ini/latest.json")
        for k, wdg in (("network.offline_strict", strict), ("network.check_updates", upd),
                       ("network.allow_model_downloads", dl), ("network.update_feed_url", feed)):
            self.w[k] = wdg
        sync = lambda: [x.setEnabled(not strict.isChecked()) for x in (upd, dl, feed)]  # noqa: E731
        strict.toggled.connect(sync)
        sync()
        form.addRow(strict)
        form.addRow(upd)
        form.addRow(dl)
        form.addRow("Update feed URL", feed)
        info = QLabel("Everything you need is installed. In offline-strict mode the app, the engine and the "
                      "embedded workspace can reach only this computer (127.0.0.1).")
        info.setWordWrap(True)
        form.addRow(info)
        return page

    # ------------------------------------------------------------ values
    def _value(self, key: str, wdg: QWidget):
        if isinstance(wdg, QCheckBox):
            return wdg.isChecked()
        if isinstance(wdg, QFontComboBox):
            return wdg.currentFont().family()
        if isinstance(wdg, QComboBox):
            return wdg.currentText().strip() if wdg.isEditable() else wdg.currentData()
        if isinstance(wdg, (QSpinBox, QDoubleSpinBox)):
            return wdg.value()
        if isinstance(wdg, QLineEdit):
            return wdg.text().strip()
        if isinstance(wdg, QListWidget):
            return [wdg.item(i).data(Qt.UserRole) for i in range(wdg.count()) if wdg.item(i).checkState() == Qt.Checked]
        raise TypeError(key)

    def apply(self) -> set:
        changed = set()
        if self.w["audio.min_speakers"].value() > self.w["audio.max_speakers"].value():
            self.w["audio.max_speakers"].setValue(self.w["audio.min_speakers"].value())
        for key, wdg in self.w.items():
            val = self._value(key, wdg)
            if self.config.get(key) != val:
                self.config.set(key, val, save=False)
                changed.add(key)
        self.config.save()
        if changed:
            self.applied.emit(changed)
        return changed

    def _ok(self) -> None:
        self.apply()
        self.accept()

    def _restore_tab_defaults(self) -> None:
        section = ["models", "compute", "audio", "output", "appearance", "network"][self.tabs.currentIndex()]
        if QMessageBox.question(self, "Restore defaults", f"Restore the defaults on this tab ({section})?") != QMessageBox.Yes:
            return
        before = dict(self.config.data[section])
        self.config.reset(section)
        changed = {f"{section}.{k}" for k, v in self.config.data[section].items() if before.get(k) != v}
        self.applied.emit(changed)
        self.accept()

    def _reset_splash(self) -> None:
        self.config.set("legal.accepted_terms_version", "")
        self.w["appearance.always_show_terms"].setChecked(True)
        QMessageBox.information(self, "Splash screen", "The Terms of Use will be shown again at the next start.")

    def _verify_models(self) -> None:
        self.models_status.setText("Verifying model files…")
        workers.start(
            lambda progress: models.verify_bundled(self.config.model_dir(), progress),
            on_done=lambda r: self.models_status.setText(r.summary()),
            on_error=lambda e: self.models_status.setText(f"Verification failed: {e.splitlines()[0]}"),
            on_progress=lambda s: self.models_status.setText(f"Checking {s}"),
        )

    def _download_model(self) -> None:
        if self.config.get("network.offline_strict") or not self.config.get("network.allow_model_downloads"):
            QMessageBox.information(self, "Model downloads are off",
                                    "Turn off offline-strict mode and allow model downloads on the "
                                    "Updates & Network tab, then try again.")
            return
        repo, ok = QInputDialog.getText(self, "Download a model", "Hugging Face repository (owner/name):")
        if not ok or "/" not in repo:
            return
        netguard.uninstall()
        self.models_status.setText(f"Downloading {repo}…")
        workers.start(
            lambda progress: models.download(repo.strip(), self.config.model_dir(), progress),
            on_done=lambda r: self.models_status.setText(f"{repo}: {r.summary().replace('bundled ', '')}"),
            on_error=lambda e: self.models_status.setText(f"Download failed: {e.splitlines()[0]}"),
            on_progress=self.models_status.setText,
        )


def needs_restart(changed: set) -> bool:
    return any(k.startswith(RESTART_KEYS) for k in changed)


def path_or_none(text: str) -> Path | None:
    return Path(text) if text else None
