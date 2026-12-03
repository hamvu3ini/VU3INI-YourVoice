"""Start VU3INI YourVoice:  runtime\\pythonw.exe -m app"""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler


def _setup_logging() -> None:
    from app import paths  # noqa: PLC0415

    paths.ensure_user_dirs()
    handler = RotatingFileHandler(paths.logs_dir() / "vu3ini.log", maxBytes=2 * 2**20, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    if os.name == "nt":
        import ctypes  # noqa: PLC0415

        # Own taskbar group and icon instead of python's.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VU3INI.YourVoice")
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    # Chromium flags for the embedded workspace: no background networking.
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS",
                          "--disable-background-networking --disable-component-update --disable-domain-reliability "
                          "--no-pings --disable-features=AutofillServerCommunication,OptimizationHints")

    _setup_logging()
    log = logging.getLogger("vu3ini")

    from PySide6.QtCore import QLockFile, Qt  # noqa: PLC0415
    from PySide6.QtGui import QGuiApplication  # noqa: PLC0415
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: PLC0415

    from app import netguard, paths, theme  # noqa: PLC0415
    from app.backend import BackendSupervisor  # noqa: PLC0415
    from app.compute import ComputeManager  # noqa: PLC0415
    from app.config import Config  # noqa: PLC0415
    from app.version import APP_NAME, __version__  # noqa: PLC0415
    from app.widgets import app_icon  # noqa: PLC0415

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)  # required before QtWebEngine
    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("VU3INI")
    app.setWindowIcon(app_icon())

    lock = QLockFile(str(paths.localdata_dir() / "instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.information(None, APP_NAME, f"{APP_NAME} is already running.")
        return 0

    config = Config()
    if config.get("network.offline_strict", True):
        netguard.install()
    theme.apply(app, config.get("appearance.theme"), config.get("appearance.ui_font_family"),
                config.get("appearance.ui_font_size"))
    log.info("Starting %s %s", APP_NAME, __version__)

    manager = ComputeManager(config)
    supervisor = BackendSupervisor(config, manager)

    from app.splash import SplashGate  # noqa: PLC0415

    splash = SplashGate(config)
    supervisor.status_text.connect(splash.set_status)
    supervisor.start()  # warm the engine up while the user reads the terms
    if splash.exec() != QDialog.Accepted:
        log.info("Terms declined; exiting")
        supervisor.stop()
        return 0

    from app.main_window import MainWindow  # noqa: PLC0415

    window = MainWindow(config, manager, supervisor)
    if supervisor.state == "ready":
        window._on_ready(supervisor.base_url)
    elif supervisor.state == "failed":
        window._on_failed(supervisor.last_error or "See Tools › Open logs.")
    window.show()
    code = app.exec()
    supervisor.stop()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
