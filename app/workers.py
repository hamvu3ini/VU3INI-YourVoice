"""Run blocking work off the UI thread and report back through signals."""
from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


class _Signals(QObject):
    progress = Signal(str)
    done = Signal(object)
    error = Signal(str)


class Task(QRunnable):
    """`fn(progress)` runs in the global thread pool; progress(str) is thread-safe."""

    def __init__(self, fn: Callable[[Callable[[str], None]], Any]):
        super().__init__()
        self.fn = fn
        self.signals = _Signals()

    def run(self) -> None:
        try:
            result = self.fn(self.signals.progress.emit)
        except Exception as exc:  # report every failure to the UI
            self.signals.error.emit(f"{exc}\n\n{traceback.format_exc(limit=3)}")
        else:
            self.signals.done.emit(result)


def start(fn, on_done=None, on_error=None, on_progress=None) -> Task:
    task = Task(fn)
    if on_done:
        task.signals.done.connect(on_done)
    if on_error:
        task.signals.error.connect(on_error)
    if on_progress:
        task.signals.progress.connect(on_progress)
    QThreadPool.globalInstance().start(task)
    return task
