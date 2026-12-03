"""Small shared widgets and image helpers."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QLabel

from . import paths


def app_icon() -> QIcon:
    ico = paths.asset("app.ico")
    return QIcon(str(ico)) if ico.exists() else QIcon(str(paths.asset("logo_round.png")))


def circular_logo(size: int, ring_color: str | None = "#38BDF8", ring: int = 2) -> QPixmap:
    """The logo cropped into a circle, rendered sharp at the screen's DPR."""
    app = QApplication.instance()
    dpr = app.devicePixelRatio() if app else 1.0
    px = int(size * dpr)
    src = QPixmap(str(paths.asset("logo_round.png")))
    if src.isNull():
        src = QPixmap(str(paths.asset("logo.png")))
    out = QPixmap(px, px)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addEllipse(QRectF(0, 0, px, px))
    p.setClipPath(clip)
    if not src.isNull():
        p.drawPixmap(0, 0, src.scaled(px, px, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
    p.setClipping(False)
    if ring_color and ring:
        w = ring * dpr
        p.setPen(QPen(QColor(ring_color), w))
        p.drawEllipse(QRectF(w / 2, w / 2, px - w, px - w))
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class LogoLabel(QLabel):
    def __init__(self, size: int, parent=None, ring_color: str | None = "#38BDF8"):
        super().__init__(parent)
        self.setObjectName("Logo")
        self.setFixedSize(size, size)
        self.setPixmap(circular_logo(size, ring_color))
        self.setStyleSheet("background: transparent;")
