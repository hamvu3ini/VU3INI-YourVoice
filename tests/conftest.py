import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication.instance() or QApplication(["vu3ini-tests"])
    yield app


@pytest.fixture
def user_dirs(tmp_path, monkeypatch):
    """Isolated %APPDATA% / %LOCALAPPDATA% for every test."""
    monkeypatch.setenv("VU3INI_APPDATA", str(tmp_path / "roaming"))
    monkeypatch.setenv("VU3INI_LOCALDATA", str(tmp_path / "local"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    if not os.environ.get("VU3INI_E2E"):
        monkeypatch.setenv("VU3INI_PAYLOAD", str(tmp_path / "no-payload"))
    return tmp_path


@pytest.fixture
def config(user_dirs):
    from app.config import Config

    return Config()
