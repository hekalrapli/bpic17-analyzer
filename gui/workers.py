"""Background QRunnable workers so heavy XES I/O and PM4Py analysis never freeze the GUI."""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Signal

from core.loader import LoadCancelledError


class WorkerSignals(QObject):
    """Qt signals emitted by background tasks."""

    progress = Signal(int, str)
    finished = Signal(object)
    error = Signal(str, str)  # (user_message, technical_detail)
    cancelled = Signal()


class FunctionWorker(QRunnable):
    """Generic cancellable background worker for QThreadPool."""

    def __init__(
        self,
        fn: Callable[..., Any],
        *args: Any,
        pass_progress: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.pass_progress = pass_progress
        self.signals = WorkerSignals()
        self._cancel_event = threading.Event()
        self.setAutoDelete(True)

    def cancel(self) -> None:
        """Signal the running computation to stop at its next checkpoint."""
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self) -> None:
        try:
            kw = dict(self.kwargs)
            if self.pass_progress:
                kw["progress_cb"] = lambda pct, msg: self.signals.progress.emit(int(pct), str(msg))
                kw["cancel_check"] = self.is_cancelled
            result = self.fn(*self.args, **kw)
            if self.is_cancelled():
                self.signals.cancelled.emit()
            else:
                self.signals.finished.emit(result)
        except LoadCancelledError:
            self.signals.cancelled.emit()
        except Exception as exc:
            self.signals.error.emit(str(exc), traceback.format_exc())
