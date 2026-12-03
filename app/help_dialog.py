"""Offline, searchable Help & User Guide (F1).

Pages are Markdown files in assets/help, ordered by file name. Search
filters the table of contents to matching pages and highlights every hit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QSplitter,
    QTextBrowser, QTextEdit, QVBoxLayout, QWidget,
)

from . import paths, theme


@dataclass
class HelpPage:
    key: str
    title: str
    markdown: str

    @property
    def plain(self) -> str:
        return re.sub(r"[#*`>|_\[\]()-]", " ", self.markdown)


def load_pages() -> list[HelpPage]:
    pages = []
    for f in sorted(paths.asset("help").glob("*.md")):
        text = f.read_text(encoding="utf-8")
        first = text.splitlines()[0] if text else f.stem
        pages.append(HelpPage(f.stem, first.lstrip("# ").strip(), text))
    return pages


def search(pages: list[HelpPage], query: str) -> list[tuple[HelpPage, int]]:
    """Pages containing every word of `query`, ranked by hit count."""
    words = [w for w in query.lower().split() if w]
    if not words:
        return [(p, 0) for p in pages]
    out = []
    for p in pages:
        hay = (p.title + " " + p.plain).lower()
        if all(w in hay for w in words):
            out.append((p, sum(hay.count(w) for w in words) + (5 if any(w in p.title.lower() for w in words) else 0)))
    return sorted(out, key=lambda t: -t[1])


class HelpDialog(QDialog):
    def __init__(self, config=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Help & User Guide")
        self.resize(940, 640)
        self.pages = load_pages()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Search the guide (e.g. CUDA, offline, shortcuts)…")
        self.search_box.setClearButtonEnabled(True)
        self.toc = QListWidget()
        self.view = QTextBrowser()
        self.view.setOpenExternalLinks(False)
        self.view.anchorClicked.connect(self._anchor)
        if config is not None:
            self.view.setFont(QFont(config.get("appearance.ui_font_family"), config.get("appearance.ui_font_size") + 1))
        self.count = QLabel("")
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("<b>Contents</b>"))
        lv.addWidget(self.toc, 1)
        lv.addWidget(self.count)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.view)
        split.setSizes([240, 700])
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(self.search_box, 1)
        lay.addLayout(top)
        lay.addWidget(split, 1)
        self._debounce = QTimer(self, singleShot=True, interval=150)
        self._debounce.timeout.connect(self.refresh)
        self.search_box.textChanged.connect(lambda _t: self._debounce.start())
        self.toc.currentItemChanged.connect(self._show_current)
        self.refresh()

    def refresh(self) -> None:
        q = self.search_box.text().strip()
        hits = search(self.pages, q)
        self.toc.blockSignals(True)
        self.toc.clear()
        for page, n in hits:
            item = QListWidgetItem(page.title + (f"  ({n})" if q else ""))
            item.setData(Qt.UserRole, page.key)
            self.toc.addItem(item)
        self.toc.blockSignals(False)
        self.count.setText(f"{len(hits)} of {len(self.pages)} pages" if q else f"{len(self.pages)} pages")
        if hits:
            self.toc.setCurrentRow(0)
            self._show_current()
        else:
            self.view.setMarkdown(f"No pages match **{q}**.")

    def page(self, key: str) -> HelpPage | None:
        return next((p for p in self.pages if p.key == key), None)

    def open_page(self, key: str) -> None:
        for i in range(self.toc.count()):
            if self.toc.item(i).data(Qt.UserRole) == key:
                self.toc.setCurrentRow(i)
                return

    def _show_current(self, *_):
        item = self.toc.currentItem()
        if not item:
            return
        page = self.page(item.data(Qt.UserRole))
        self.view.setMarkdown(page.markdown)
        self.highlight(self.search_box.text())

    def highlight(self, query: str) -> int:
        """Highlight every occurrence of each query word; returns the hit count."""
        sels = []
        p = theme.current()
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(p.accent))
        fmt.setForeground(QColor(p.accent_text))
        doc = self.view.document()
        first = None
        for word in [w for w in query.split() if w]:
            cur = QTextCursor(doc)
            while True:
                cur = doc.find(word, cur, QTextDocument.FindFlag(0))
                if cur.isNull():
                    break
                sel = QTextEdit.ExtraSelection()
                sel.cursor = cur
                sel.format = fmt
                sels.append(sel)
                if first is None:
                    first = QTextCursor(cur)
        self.view.setExtraSelections(sels)
        if first is not None:
            self.view.setTextCursor(first)
            self.view.ensureCursorVisible()
        return len(sels)

    def _anchor(self, url) -> None:
        target = url.toString()
        if target.startswith("help:"):
            self.open_page(target[5:])
        else:
            from PySide6.QtGui import QDesktopServices  # noqa: PLC0415

            QDesktopServices.openUrl(url)
