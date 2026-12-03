"""Help › About: version, build, system/CUDA summary, credits and contact."""
from __future__ import annotations

import platform
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QTabWidget, QTextBrowser, QVBoxLayout,
)

from . import legal
from .version import APP_NAME, CONTACT_EMAIL, SPLASH_CREDIT, UPSTREAM_URL, __version__, build_info
from .widgets import LogoLabel


def system_summary(manager) -> str:
    prof = manager.profile()
    info = build_info()
    rows = [
        ("Windows", f"{platform.platform()}"),
        ("CPU", f"{prof.cpu_name} · {prof.physical_cores} cores / {prof.logical_cores} threads"),
        ("Memory", f"{prof.ram_total_gb} GB"),
    ]
    for g in prof.gpus:
        rows.append((f"GPU {g.index}", f"{g.name} · {g.total_mb} MB · NVIDIA driver {g.driver}"))
    if not prof.gpus:
        rows.append(("GPU", "No NVIDIA GPU detected (CPU mode)"))
    rows += [
        ("Compute plan", manager.plan().reason),
        ("PyTorch / CUDA", info.get("torch", "see engine log") + (f" · CUDA {info['cuda']}" if info.get("cuda") else "")),
        ("Shell Python", sys.version.split()[0]),
        ("Engine", f"VoiceStudio {info.get('upstream_version', '')} @ {info.get('upstream_commit', '')[:10]}"),
    ]
    return "<table cellspacing=4>" + "".join(f"<tr><td><b>{k}</b></td><td>{v}</td></tr>" for k, v in rows) + "</table>"


def credits_html() -> str:
    core = "".join(
        f"<li><b>{c.name}</b> — {c.who} <span style='opacity:.75'>({c.licence})</span>"
        + (f"<br><a href='{c.url}'>{c.url}</a>" if c.url else "") + "</li>"
        for c in legal.CORE_CREDITS
    )
    extra = legal.bundled_credits()
    contributors = ", ".join(extra.get("upstream_contributors") or []) or "see the VoiceStudio repository"
    pkgs = "".join(
        f"<tr><td>{p['name']}</td><td>{p.get('version', '')}</td><td>{p.get('license', '')}</td><td>{p.get('author', '')}</td></tr>"
        for p in extra.get("packages") or []
    )
    table = (f"<h3>All bundled packages ({len(extra.get('packages') or [])})</h3>"
             "<table cellspacing=3><tr><th align=left>Package</th><th align=left>Version</th>"
             f"<th align=left>Licence</th><th align=left>Author</th></tr>{pkgs}</table>") if pkgs else ""
    return f"<h3>Thank you</h3><ul>{core}</ul><p><b>VoiceStudio contributors:</b> {contributors}</p>{table}"


class AboutDialog(QDialog):
    def __init__(self, manager, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.resize(640, 560)
        info = build_info()
        head = QHBoxLayout()
        head.addWidget(LogoLabel(96, self))
        title = QLabel(
            f"<div style='font-size:18pt;font-weight:800'>{APP_NAME}</div>"
            f"<div>Version <b>{__version__}</b> · built {info.get('build_date', 'from source (development)')}</div>"
            f"<div>{SPLASH_CREDIT}</div>"
            f"<div>Contact: <a href='mailto:{CONTACT_EMAIL}'>{CONTACT_EMAIL}</a></div>"
            f"<div>Powered by <a href='{UPSTREAM_URL}'>VoiceStudio</a> (AGPL-3.0)</div>"
        )
        title.setObjectName("AboutTitle")
        title.setOpenExternalLinks(True)
        title.setTextInteractionFlags(Qt.TextBrowserInteraction)
        head.addWidget(title, 1)
        tabs = QTabWidget()
        sysview = QTextBrowser()
        sysview.setHtml(system_summary(manager))
        cred = QTextBrowser()
        cred.setOpenExternalLinks(True)
        cred.setHtml(credits_html())
        cred.setObjectName("Credits")
        terms = QTextBrowser()
        terms.setHtml(legal.terms_html() + f"<p><i>{legal.ACCEPT_NOTICE}</i></p>")
        tabs.addTab(sysview, "System")
        tabs.addTab(cred, "Credits")
        tabs.addTab(terms, "Terms of Use")
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(tabs, 1)
        lay.addWidget(buttons)
