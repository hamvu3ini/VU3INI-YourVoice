"""Light / dark palettes and the application style sheet."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str          # window background
    surface: str     # cards, header, footer
    surface_alt: str # inputs, list rows
    border: str
    text: str
    text_muted: str
    accent: str
    accent_strong: str
    accent_text: str  # text on accent buttons
    warn_bg: str
    warn_text: str


LIGHT = Palette(
    name="light",
    bg="#FFFFFF",
    surface="#F1F5F9",
    surface_alt="#FFFFFF",
    border="#CBD5E1",
    text="#0F172A",
    text_muted="#475569",
    accent="#38BDF8",
    accent_strong="#0284C7",
    accent_text="#FFFFFF",
    warn_bg="#FEF3C7",
    warn_text="#78350F",
)

DARK = Palette(
    name="dark",
    bg="#0F172A",
    surface="#1E293B",
    surface_alt="#0F172A",
    border="#334155",
    text="#E2E8F0",
    text_muted="#94A3B8",
    accent="#38BDF8",
    accent_strong="#38BDF8",
    accent_text="#0F172A",
    warn_bg="#422006",
    warn_text="#FDE68A",
)


def system_prefers_dark() -> bool:
    app = QApplication.instance()
    if app is None:
        return False
    try:
        return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt < 6.5
        return False


def resolve(theme_setting: str) -> Palette:
    if theme_setting == "dark":
        return DARK
    if theme_setting == "system":
        return DARK if system_prefers_dark() else LIGHT
    return LIGHT


def stylesheet(p: Palette, font_family: str = "Segoe UI", font_size: int = 10) -> str:
    return f"""
* {{ font-family: "{font_family}"; font-size: {font_size}pt; }}
QWidget {{ background: {p.bg}; color: {p.text}; }}
QMainWindow, QDialog {{ background: {p.bg}; }}
QToolTip {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.border}; padding: 4px; }}

#Header, #Footer {{ background: {p.surface}; border: 0; }}
#Header {{ border-bottom: 1px solid {p.border}; }}
#Footer {{ border-top: 1px solid {p.border}; }}
#Header QLabel, #Footer QLabel {{ background: transparent; }}
#AppTitle {{ font-size: {font_size + 4}pt; font-weight: 700; color: {p.text}; }}
#FooterCredit {{ color: {p.text_muted}; font-weight: 600; }}
#FooterStatus, #Telemetry {{ color: {p.text_muted}; }}
#Header QLabel#ComputeBadge {{ background: {p.accent_strong}; color: {p.accent_text}; border-radius: 9px;
                 padding: 2px 10px; font-weight: 700; font-size: {font_size - 1}pt; }}
#Header QLabel#ComputeBadge[mode="CPU"] {{ background: {p.text_muted}; color: {p.bg}; }}

#Banner {{ background: {p.warn_bg}; border-bottom: 1px solid {p.border}; }}
#Banner QLabel {{ background: transparent; color: {p.warn_text}; }}

QPushButton, QToolButton {{ background: {p.surface_alt}; color: {p.text}; border: 1px solid {p.border};
              border-radius: 6px; padding: 5px 12px; }}
QPushButton:hover, QToolButton:hover {{ border-color: {p.accent}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {p.surface}; }}
QPushButton:disabled {{ color: {p.text_muted}; }}
QPushButton#Primary {{ background: {p.accent_strong}; color: {p.accent_text}; border-color: {p.accent_strong}; font-weight: 700; }}
QPushButton#Primary:hover {{ background: {p.accent}; border-color: {p.accent}; }}
QPushButton#Danger {{ color: {p.text}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QTextBrowser, QListWidget {{
    background: {p.surface_alt}; color: {p.text}; border: 1px solid {p.border}; border-radius: 6px; padding: 4px;
    selection-background-color: {p.accent}; selection-color: {p.accent_text}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QListWidget:focus {{ border-color: {p.accent}; }}
QComboBox QAbstractItemView {{ background: {p.surface_alt}; color: {p.text}; border: 1px solid {p.border};
    selection-background-color: {p.accent}; selection-color: {p.accent_text}; }}
QListWidget::item {{ padding: 6px; border-radius: 4px; }}
QListWidget::item:selected {{ background: {p.accent}; color: {p.accent_text}; }}

QTabWidget::pane {{ border: 1px solid {p.border}; border-radius: 6px; top: -1px; background: {p.bg}; }}
QTabBar::tab {{ background: {p.surface}; color: {p.text_muted}; border: 1px solid {p.border}; padding: 6px 14px;
                border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 2px; }}
QTabBar::tab:selected {{ background: {p.bg}; color: {p.text}; border-bottom-color: {p.bg}; }}

QGroupBox {{ border: 1px solid {p.border}; border-radius: 6px; margin-top: 12px; padding-top: 6px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {p.accent_strong}; font-weight: 700; }}
QCheckBox, QRadioButton, QLabel {{ background: transparent; }}

QProgressBar {{ background: {p.surface}; border: 1px solid {p.border}; border-radius: 6px; text-align: center; height: 14px; }}
QProgressBar::chunk {{ background: {p.accent}; border-radius: 5px; }}

QMenuBar {{ background: {p.surface}; color: {p.text}; }}
QMenuBar::item:selected {{ background: {p.accent}; color: {p.accent_text}; }}
QMenu {{ background: {p.surface}; color: {p.text}; border: 1px solid {p.border}; }}
QMenu::item:selected {{ background: {p.accent}; color: {p.accent_text}; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {p.border}; border-radius: 5px; min-height: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {p.border}; border-radius: 5px; min-width: 24px; }}
"""


def qpalette(p: Palette) -> QPalette:
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(p.bg))
    pal.setColor(QPalette.WindowText, QColor(p.text))
    pal.setColor(QPalette.Base, QColor(p.surface_alt))
    pal.setColor(QPalette.AlternateBase, QColor(p.surface))
    pal.setColor(QPalette.Text, QColor(p.text))
    pal.setColor(QPalette.Button, QColor(p.surface))
    pal.setColor(QPalette.ButtonText, QColor(p.text))
    pal.setColor(QPalette.Highlight, QColor(p.accent))
    pal.setColor(QPalette.HighlightedText, QColor(p.accent_text))
    pal.setColor(QPalette.Link, QColor(p.accent_strong))
    pal.setColor(QPalette.PlaceholderText, QColor(p.text_muted))
    return pal


def apply(app: QApplication, theme_setting: str, font_family: str, font_size: int) -> Palette:
    p = resolve(theme_setting)
    app.setPalette(qpalette(p))
    app.setFont(QFont(font_family, font_size))
    app.setStyleSheet(stylesheet(p, font_family, font_size))
    app.setProperty("vu3ini_theme", p.name)
    return p


def current(app: QApplication | None = None) -> Palette:
    app = app or QApplication.instance()
    return DARK if app is not None and app.property("vu3ini_theme") == "dark" else LIGHT
