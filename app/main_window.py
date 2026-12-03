"""Main window: branded header, VoiceStudio workspace, banner and footer."""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from . import netguard, paths, theme, updates, workers
from .about_dialog import AboutDialog
from .help_dialog import HelpDialog
from .settings_dialog import SettingsDialog, needs_restart
from .tools_dialog import ToolsDialog
from .version import APP_NAME, AUTHOR_CREDIT, __version__
from .widgets import LogoLabel, app_icon


def _make_interceptor(config):
    from PySide6.QtWebEngineCore import QWebEngineUrlRequestInterceptor  # noqa: PLC0415

    class LoopbackOnlyInterceptor(QWebEngineUrlRequestInterceptor):
        """Blocks every non-local request from the workspace in offline-strict mode."""

        def interceptRequest(self, info):  # noqa: N802 (Qt API)
            url = info.requestUrl()
            if url.scheme() in ("http", "https", "ws", "wss") and not netguard.is_loopback_host(url.host()):
                if config.get("network.offline_strict", True):
                    info.block(True)

    return LoopbackOnlyInterceptor()


class MainWindow(QMainWindow):
    def __init__(self, config, manager, supervisor, embed_web: bool = True):
        super().__init__()
        self.config = config
        self.manager = manager
        self.supervisor = supervisor
        self.embed_web = embed_web
        self.web = None
        self._help: HelpDialog | None = None
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1360, 860)
        self.setMinimumSize(900, 600)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_header())
        root.addWidget(self._build_banner())
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_loading_page())   # 0
        self.stack.addWidget(QWidget())                    # 1 placeholder for the web view
        self.stack.addWidget(self._build_error_page())     # 2
        root.addWidget(self.stack, 1)
        root.addWidget(self._build_footer())
        self.setCentralWidget(central)
        self._build_menus()

        supervisor.status_text.connect(self.set_status)
        supervisor.ready.connect(self._on_ready)
        supervisor.failed.connect(self._on_failed)
        supervisor.oom_fallback.connect(self.show_banner)
        supervisor.state_changed.connect(self._on_state)
        supervisor.log_line.connect(self._append_log)

        self._telemetry = QTimer(self, interval=2000)
        self._telemetry.timeout.connect(self.update_telemetry)
        self._telemetry.start()
        self.update_badge()
        geo = config.get("window.geometry")
        if geo:
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        if config.get("network.check_updates") and not config.get("network.offline_strict"):
            QTimer.singleShot(4000, self.check_updates)

    # ------------------------------------------------------------ layout
    def _build_header(self) -> QWidget:
        header = QFrame(objectName="Header")
        header.setFixedHeight(58)
        h = QHBoxLayout(header)
        h.setContentsMargins(12, 6, 12, 6)
        h.setSpacing(10)
        self.logo = LogoLabel(42, header)
        self.title_label = QLabel(APP_NAME, objectName="AppTitle")
        self.badge = QLabel("…", objectName="ComputeBadge")
        self.badge.setToolTip("Where the voice model runs")
        h.addWidget(self.logo)
        h.addWidget(self.title_label)
        h.addWidget(self.badge, 0, Qt.AlignVCenter)
        h.addStretch(1)
        self.telemetry_label = QLabel("", objectName="Telemetry")
        h.addWidget(self.telemetry_label)
        self.theme_btn = QToolButton(objectName="ThemeToggle")
        self.theme_btn.setToolTip("Switch light / dark theme (Ctrl+Shift+L)")
        self.theme_btn.clicked.connect(self.toggle_theme)
        self._sync_theme_button()
        settings_btn = QToolButton(text="⚙ Settings")
        settings_btn.clicked.connect(self.open_settings)
        help_btn = QToolButton(text="? Help")
        help_btn.clicked.connect(self.open_help)
        for b in (self.theme_btn, settings_btn, help_btn):
            b.setCursor(Qt.PointingHandCursor)
            h.addWidget(b)
        return header

    def _build_banner(self) -> QWidget:
        self.banner = QFrame(objectName="Banner")
        b = QHBoxLayout(self.banner)
        b.setContentsMargins(12, 6, 8, 6)
        self.banner_text = QLabel("")
        self.banner_text.setWordWrap(True)
        close = QToolButton(text="✕")
        close.clicked.connect(self.banner.hide)
        b.addWidget(self.banner_text, 1)
        b.addWidget(close)
        self.banner.hide()
        return self.banner

    def _build_loading_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addStretch(1)
        v.addWidget(LogoLabel(120, page), 0, Qt.AlignHCenter)
        self.loading_title = QLabel("Starting the voice engine…")
        self.loading_title.setAlignment(Qt.AlignCenter)
        self.loading_title.setStyleSheet("font-size: 14pt; font-weight: 700;")
        v.addWidget(self.loading_title)
        bar = QProgressBar()
        bar.setRange(0, 0)
        bar.setFixedWidth(360)
        v.addWidget(bar, 0, Qt.AlignHCenter)
        self.loading_status = QLabel("")
        self.loading_status.setAlignment(Qt.AlignCenter)
        v.addWidget(self.loading_status)
        self.log_view = QPlainTextEdit(readOnly=True)
        self.log_view.setMaximumBlockCount(400)
        self.log_view.setFixedHeight(150)
        self.log_view.setVisible(False)
        toggle = QPushButton("Show engine log")
        toggle.setFixedWidth(180)
        toggle.clicked.connect(lambda: (self.log_view.setVisible(not self.log_view.isVisible()),
                                        toggle.setText("Hide engine log" if self.log_view.isVisible() else "Show engine log")))
        v.addWidget(toggle, 0, Qt.AlignHCenter)
        v.addWidget(self.log_view)
        v.addStretch(2)
        return page

    def _build_error_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.addStretch(1)
        self.error_label = QLabel("")
        self.error_label.setWordWrap(True)
        self.error_label.setAlignment(Qt.AlignCenter)
        self.error_label.setStyleSheet("font-size: 12pt;")
        v.addWidget(self.error_label)
        row = QHBoxLayout()
        row.addStretch(1)
        retry = QPushButton("Try again", objectName="Primary")
        retry.clicked.connect(self.restart_engine)
        logs = QPushButton("Open logs")
        logs.clicked.connect(self.open_logs)
        helpb = QPushButton("Troubleshooting")
        helpb.clicked.connect(lambda: self.open_help("04-cuda-troubleshooting"))
        for b in (retry, logs, helpb):
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(2)
        return page

    def _build_footer(self) -> QWidget:
        footer = QFrame(objectName="Footer")
        footer.setFixedHeight(28)
        f = QHBoxLayout(footer)
        f.setContentsMargins(12, 0, 12, 0)
        self.footer_credit = QLabel(AUTHOR_CREDIT, objectName="FooterCredit")
        self.footer_status = QLabel("", objectName="FooterStatus")
        f.addWidget(self.footer_credit)  # bottom-left, on every screen
        f.addStretch(1)
        f.addWidget(self.footer_status)
        f.addWidget(QLabel(f"v{__version__}", objectName="FooterStatus"))
        return footer

    def _build_menus(self) -> None:
        mb = self.menuBar()

        def act(menu, text, slot, shortcut=None):
            a = QAction(text, self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
                a.setShortcutContext(Qt.ApplicationShortcut)
            a.triggered.connect(slot)
            menu.addAction(a)
            return a

        m = mb.addMenu("&File")
        act(m, "Open output folder", self.open_output_folder, "Ctrl+O")
        act(m, "Open data folder", lambda: self._open_path(paths.default_data_dir()))
        m.addSeparator()
        act(m, "Settings…", self.open_settings, "Ctrl+,")
        m.addSeparator()
        act(m, "Exit", self.close, "Ctrl+Q")
        m = mb.addMenu("&View")
        act(m, "Switch light / dark theme", self.toggle_theme, "Ctrl+Shift+L")
        act(m, "Reload workspace", self.reload_workspace, "Ctrl+R")
        act(m, "Full screen", self.toggle_fullscreen, "F11")
        m = mb.addMenu("&Tools")
        act(m, "Batch Transcribe && Transcript Export…", self.open_tools, "Ctrl+T")
        act(m, "Restart engine", self.restart_engine, "Ctrl+Shift+R")
        act(m, "Open logs", self.open_logs)
        m = mb.addMenu("&Help")
        act(m, "Help && User Guide", self.open_help, "F1")
        act(m, "Keyboard shortcuts", lambda: self.open_help("07-shortcuts"))
        act(m, "Troubleshooting", lambda: self.open_help("04-cuda-troubleshooting"))
        m.addSeparator()
        act(m, "About VU3INI YourVoice", self.open_about)

    # ------------------------------------------------------------ engine
    def set_status(self, text: str) -> None:
        self.footer_status.setText(text)
        self.loading_status.setText(text)

    def _append_log(self, line: str) -> None:
        self.log_view.appendPlainText(line)

    def _on_state(self, state: str) -> None:
        self.update_badge()
        if state in ("starting", "restarting"):
            self.loading_title.setText("Restarting the voice engine…" if state == "restarting" else "Starting the voice engine…")
            self.stack.setCurrentIndex(0)
        elif state == "warming":
            self.loading_title.setText("Preparing speech engines…")
            self.stack.setCurrentIndex(0)

    def _on_ready(self, url: str) -> None:
        self.update_badge()
        if not self.embed_web:
            return
        if self.web is None:
            self._create_web()
        self.web.setUrl(QUrl(url + "/"))
        self.stack.setCurrentIndex(1)

    def _on_failed(self, reason: str) -> None:
        self.error_label.setText(f"<b>The voice engine could not start.</b><br>{reason}")
        self.stack.setCurrentIndex(2)
        self.set_status("Engine stopped")

    def _create_web(self) -> None:
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings  # noqa: PLC0415
        from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: PLC0415

        profile = QWebEngineProfile("VU3INI_YourVoice", self)
        store = paths.localdata_dir() / "webview"
        profile.setPersistentStoragePath(str(store / "storage"))
        profile.setCachePath(str(store / "cache"))
        self._interceptor = _make_interceptor(self.config)
        profile.setUrlRequestInterceptor(self._interceptor)
        profile.downloadRequested.connect(self._on_download)
        page = QWebEnginePage(profile, self)
        s = page.settings()
        s.setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, False)
        s.setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)
        s.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        page.featurePermissionRequested.connect(self._on_permission)
        page.newWindowRequested.connect(self._on_new_window)
        view = QWebEngineView(self)
        view.setPage(page)
        old = self.stack.widget(1)
        self.stack.removeWidget(old)
        old.deleteLater()
        self.stack.insertWidget(1, view)
        self.web = view

    def _on_permission(self, origin, feature):
        from PySide6.QtWebEngineCore import QWebEnginePage  # noqa: PLC0415

        page = self.web.page()
        allowed = {QWebEnginePage.MediaAudioCapture, QWebEnginePage.MediaVideoCapture,
                   QWebEnginePage.MediaAudioVideoCapture, QWebEnginePage.Notifications}
        local = netguard.is_loopback_host(origin.host())
        policy = QWebEnginePage.PermissionGrantedByUser if (local and feature in allowed) else QWebEnginePage.PermissionDeniedByUser
        page.setFeaturePermission(origin, feature, policy)

    def _on_new_window(self, request):
        url = request.requestedUrl()
        if netguard.is_loopback_host(url.host()):
            self.web.setUrl(url)
        elif not self.config.get("network.offline_strict", True):
            QDesktopServices.openUrl(url)

    def _on_download(self, download):
        out = self.config.output_dir()
        out.mkdir(parents=True, exist_ok=True)
        name, _ = QFileDialog.getSaveFileName(self, "Save file", str(out / download.downloadFileName()))
        if not name:
            download.cancel()
            return
        download.setDownloadDirectory(str(Path(name).parent))
        download.setDownloadFileName(Path(name).name)
        download.accept()
        download.isFinishedChanged.connect(lambda: self.set_status(f"Saved {Path(name).name}"))

    def restart_engine(self) -> None:
        self.manager.clear_forced_cpu()
        self.banner.hide()
        self.supervisor.restart("Restarting the voice engine…")

    def reload_workspace(self) -> None:
        if self.web is not None:
            self.web.reload()

    # ------------------------------------------------------------ chrome
    def update_badge(self) -> None:
        plan = self.supervisor.plan or self.manager.plan()
        self.badge.setText(plan.badge)
        self.badge.setProperty("mode", plan.badge)
        self.badge.setToolTip(plan.reason)
        self.badge.style().unpolish(self.badge)
        self.badge.style().polish(self.badge)

    def update_telemetry(self) -> None:
        snap = self.manager.telemetry.snapshot()
        text = f"CPU {snap['cpu_percent']:.0f}% · RAM {snap['ram_used_gb']}/{snap['ram_total_gb']} GB"
        for g in snap["gpus"]:
            text += f" · GPU{g.index} {g.util_percent}% · VRAM {g.used_mb / 1024:.1f}/{g.total_mb / 1024:.1f} GB"
        self.telemetry_label.setText(text)

    def show_banner(self, text: str) -> None:
        self.banner_text.setText(text)
        self.banner.show()

    def _sync_theme_button(self) -> None:
        dark = theme.current().name == "dark"
        self.theme_btn.setText("☀ Light" if dark else "☾ Dark")

    def toggle_theme(self) -> None:
        new = "light" if theme.current().name == "dark" else "dark"
        self.config.set("appearance.theme", new)
        self.apply_appearance()

    def apply_appearance(self) -> None:
        theme.apply(QApplication.instance(), self.config.get("appearance.theme"),
                    self.config.get("appearance.ui_font_family"), self.config.get("appearance.ui_font_size"))
        self.logo.setPixmap(self.logo.pixmap())  # repaint
        self._sync_theme_button()
        self.update_badge()

    def toggle_fullscreen(self) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.config, self.manager, self)
        dlg.applied.connect(self._settings_applied)
        dlg.exec()

    def _settings_applied(self, changed: set) -> None:
        if any(k.startswith("appearance.") for k in changed):
            self.apply_appearance()
        if "network.offline_strict" in changed:
            if self.config.get("network.offline_strict"):
                netguard.install()
            else:
                netguard.uninstall()
        if needs_restart(changed):
            self.manager.profile(refresh=True)
            self.manager.clear_forced_cpu()
            self.supervisor.restart("Applying new settings: restarting the voice engine…")
        self.update_badge()

    def open_help(self, page: str | None = None) -> None:
        if self._help is None:
            self._help = HelpDialog(self.config, self)
        self._help.show()
        self._help.raise_()
        if isinstance(page, str):
            self._help.open_page(page)

    def open_about(self) -> None:
        AboutDialog(self.manager, self).exec()

    def open_tools(self) -> None:
        ToolsDialog(self.config, self.manager, self.supervisor, self.show_banner, self).exec()

    def open_output_folder(self) -> None:
        out = self.config.output_dir()
        out.mkdir(parents=True, exist_ok=True)
        self._open_path(out)

    def open_logs(self) -> None:
        self._open_path(paths.logs_dir())

    @staticmethod
    def _open_path(p: Path) -> None:
        p.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(p))  # noqa: S606
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def check_updates(self) -> None:
        feed = self.config.get("network.update_feed_url")
        if not feed:
            return
        workers.start(
            lambda _p: updates.check(feed, __version__),
            on_done=lambda entry: entry and self._offer_update(entry),
            on_error=lambda e: self.set_status("Update check failed"),
        )

    def _offer_update(self, entry: dict) -> None:
        if QMessageBox.question(self, "Update available",
                                f"Version {entry['version']} is available.\n\n{entry.get('notes', '')}\n\nOpen the download page?") == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl(entry["url"]))

    def closeEvent(self, event):  # noqa: N802 (Qt API)
        self.config.set("window.geometry", bytes(self.saveGeometry().toBase64()).decode())
        self._telemetry.stop()
        self.supervisor.stop()
        super().closeEvent(event)
