"""4 in × 3 in rounded splash that doubles as the Terms of Use gate."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)

from . import legal, paths, theme
from .version import APP_NAME, SPLASH_CREDIT, __version__
from .widgets import LogoLabel

# 4 in × 3 in at the Windows reference density of 96 DPI. Qt 6 scales these
# device-independent pixels by the monitor's scale factor, so the window
# keeps the same physical proportions on 100 %, 150 % or 200 % displays.
REFERENCE_DPI = 96
SPLASH_INCHES = (4.0, 3.0)
SPLASH_SIZE = QSize(round(SPLASH_INCHES[0] * REFERENCE_DPI), round(SPLASH_INCHES[1] * REFERENCE_DPI))
RADIUS = 16


class SplashGate(QDialog):
    """Blocks until the user agrees (Accepted) or declines (Rejected)."""

    def __init__(self, config, status_provider=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.config = config
        self.palette_ = theme.current()
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedSize(SPLASH_SIZE)
        self.setWindowTitle(f"{APP_NAME} — Terms of Use")
        self._drag: QPoint | None = None
        cover = paths.asset("cover.png")
        self._cover = QPixmap(str(cover)) if cover.exists() else QPixmap()

        p = self.palette_
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 10)
        root.setSpacing(6)

        # -- header: circular logo, title, version, creator -------------
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(LogoLabel(58, self, ring_color=p.accent))
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self.title = QLabel(APP_NAME)
        self.title.setObjectName("SplashTitle")
        self.title.setStyleSheet(f"font-size: 15pt; font-weight: 800; color: {p.text}; background: transparent;")
        self.version = QLabel(f"v{__version__}")
        self.version.setObjectName("SplashVersion")
        self.version.setStyleSheet(
            f"background: {p.accent_strong}; color: {p.accent_text}; border-radius: 7px;"
            " padding: 0 7px; font-size: 7.5pt; font-weight: 700;"
        )
        self.version.setFixedHeight(15)
        vrow = QHBoxLayout()
        vrow.setSpacing(6)
        vrow.addWidget(self.title)
        vrow.addWidget(self.version, 0, Qt.AlignVCenter)
        vrow.addStretch(1)
        self.creator = QLabel(SPLASH_CREDIT)
        self.creator.setObjectName("SplashCreator")
        self.creator.setStyleSheet(f"font-size: 9pt; font-weight: 600; color: {p.accent_strong}; background: transparent;")
        self.status = QLabel("Preparing the voice engine…")
        self.status.setObjectName("SplashStatus")
        self.status.setStyleSheet(f"font-size: 7.5pt; color: {p.text_muted}; background: transparent;")
        titles.addLayout(vrow)
        titles.addWidget(self.creator)
        titles.addWidget(self.status)
        head.addLayout(titles, 1)
        root.addLayout(head)

        # -- scrollable attributions + terms ----------------------------
        self.terms = QTextBrowser(self)
        self.terms.setObjectName("SplashTerms")
        self.terms.setOpenExternalLinks(False)
        self.terms.setStyleSheet(
            f"QTextBrowser {{ background: {p.surface_alt}; color: {p.text}; border: 1px solid {p.border};"
            f" border-radius: 8px; padding: 2px 4px; font-size: 7.5pt; }}"
        )
        self.terms.setHtml(
            f"<div style='font-size:7.5pt'>{legal.splash_attribution_html()}"
            f"<hr style='border:0'>{legal.terms_html(p.text_muted)}</div>"
        )
        root.addWidget(self.terms, 1)

        self.notice = QLabel(legal.ACCEPT_NOTICE)
        self.notice.setObjectName("SplashNotice")
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet(f"font-size: 7pt; font-style: italic; color: {p.text}; background: transparent;")
        root.addWidget(self.notice)

        # -- buttons ----------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(8)
        self.decline_btn = QPushButton("Decline / Exit")
        self.decline_btn.setObjectName("Danger")
        self.agree_btn = QPushButton("Agree / OK")
        self.agree_btn.setObjectName("Primary")
        self.agree_btn.setDefault(True)
        for b in (self.decline_btn, self.agree_btn):
            b.setFixedHeight(26)
            b.setCursor(Qt.PointingHandCursor)
        row.addWidget(self.decline_btn)
        row.addStretch(1)
        row.addWidget(self.agree_btn)
        root.addLayout(row)

        self.decline_btn.clicked.connect(self.reject)
        self.agree_btn.clicked.connect(self._agree)

        # Returning users who turned off "always show terms" get a short
        # credits splash that continues by itself; the gate is still the
        # first screen whenever the Terms version changes.
        accepted = config.get("legal.accepted_terms_version") == legal.TERMS_VERSION
        self.quick_mode = accepted and not config.get("appearance.always_show_terms", True)
        if self.quick_mode:
            self.notice.setText("Terms accepted earlier. Starting…")
            self.decline_btn.hide()
            self.agree_btn.setText("Continue")
            QTimer.singleShot(2500, self._agree)

    # ---- behaviour -----------------------------------------------------
    def _agree(self) -> None:
        if self.result() == QDialog.Accepted:
            return  # the quick-mode timer can fire after a click
        self.config.set("legal.accepted_terms_version", legal.TERMS_VERSION)
        self.accept()

    def set_status(self, text: str) -> None:
        self.status.setText(text)

    def physical_size_inches(self) -> tuple[float, float]:
        """Width/height in inches at the Windows reference density."""
        return self.width() / REFERENCE_DPI, self.height() / REFERENCE_DPI

    def keyPressEvent(self, event):  # Esc declines, Enter agrees
        if event.key() == Qt.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _e):
        self._drag = None

    def paintEvent(self, _event):
        p = self.palette_
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, RADIUS, RADIUS)
        painter.setClipPath(path)
        if not self._cover.isNull():
            painter.drawPixmap(self.rect(), self._cover.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
            veil = QColor(p.bg)
            veil.setAlpha(205)
            painter.fillRect(self.rect(), veil)
        else:
            g = QLinearGradient(0, 0, 0, self.height())
            if p.name == "dark":
                g.setColorAt(0, QColor("#1E293B"))
                g.setColorAt(1, QColor("#0F172A"))
            else:
                g.setColorAt(0, QColor("#FFFFFF"))
                g.setColorAt(1, QColor("#E0F2FE"))
            painter.fillRect(self.rect(), g)
            # the logo's blue disc, echoed as a soft corner arc
            painter.setPen(Qt.NoPen)
            arc = QColor(p.accent)
            arc.setAlpha(40)
            painter.setBrush(arc)
            painter.drawEllipse(QRectF(self.width() * 0.62, -self.height() * 0.35, self.width() * 0.6, self.width() * 0.6))
        painter.setClipping(False)
        painter.setPen(QPen(QColor(p.accent), 1.5))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)
        painter.end()
