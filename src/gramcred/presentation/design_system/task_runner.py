"""Reusable background task runner for non-SQLite CPU, file, crypto, and network work.

CRITICAL: Never pass a ``sqlite3.Connection`` or touch any ``QWidget`` from a
``TaskRunner`` job. All SQLite reads/writes MUST go through ``DbExecutor``.

Cancellation is cooperative via ``threading.Event`` because ``QThreadPool.clear()``
only removes unstarted queued runnables and cannot forcibly terminate running tasks.
"""

from __future__ import annotations

import os
import threading
from typing import TYPE_CHECKING, Any, Literal, TypeVar

import structlog
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

if TYPE_CHECKING:
    from collections.abc import Callable

logger = structlog.get_logger("gramcred.ui.task_runner")

T = TypeVar("T")
DedupeMode = Literal["cancel_previous", "reject_if_running", "allow"]


class TaskCancelledError(RuntimeError):
    """Raised or emitted internally when a task exits via cooperative cancellation."""


class TaskHandle:
    """Handle representing a submitted background job."""

    def __init__(self, key: str, task_id: int, cancel_event: threading.Event) -> None:
        self._key = key
        self._task_id = task_id
        self._cancel_event = cancel_event

    @property
    def key(self) -> str:
        return self._key

    @property
    def task_id(self) -> int:
        return self._task_id

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def cancel(self) -> None:
        """Signal cooperative cancellation to the running or queued task."""
        self._cancel_event.set()


class _TaskSignals(QObject):
    """Queued signal bridge delivering task progress, result, or error to the GUI thread."""

    progress = Signal(str, int, int, str)       # key, task_id, percent, message
    finished = Signal(str, int, object, object) # key, task_id, result, error


class _TaskRunnable(QRunnable):
    """Background runnable strictly isolated from SQLite and QWidget instances."""

    def __init__(
        self,
        *,
        key: str,
        task_id: int,
        fn: Callable[[threading.Event, Callable[[int, str], None]], Any],
        cancel_event: threading.Event,
        signals: _TaskSignals,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._key = key
        self._task_id = task_id
        self._fn = fn
        self._cancel_event = cancel_event
        self._signals = signals

    def run(self) -> None:
        if self._cancel_event.is_set():
            self._signals.finished.emit(
                self._key, self._task_id, None, TaskCancelledError("Cancelled before start")
            )
            return

        def _report(percent: int, message: str = "") -> None:
            clamped = max(0, min(100, int(percent)))
            self._signals.progress.emit(self._key, self._task_id, clamped, message)

        try:
            result = self._fn(self._cancel_event, _report)
        except TaskCancelledError as exc:
            self._signals.finished.emit(self._key, self._task_id, None, exc)
            return
        except Exception as exc:
            logger.warning("task_runner.task_failed", key=self._key, error_type=type(exc).__name__)
            self._signals.finished.emit(self._key, self._task_id, None, exc)
            return

        if self._cancel_event.is_set():
            self._signals.finished.emit(
                self._key, self._task_id, None, TaskCancelledError("Cancelled before completion")
            )
            return
        self._signals.finished.emit(self._key, self._task_id, result, None)


class TaskRunner(QObject):
    """Bounded worker pool for non-database background work with cooperative cancellation."""

    active_count_changed = Signal(int)

    def __init__(self, max_workers: int | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        default_workers = max(2, min(4, os.cpu_count() or 2))
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(max(1, max_workers if max_workers is not None else default_workers))
        self._lock = threading.Lock()
        self._shutting_down = False
        self._closed = False
        self._next_id = 0
        self._latest_id_by_key: dict[str, int] = {}
        self._active_handles: dict[int, TaskHandle] = {}
        self._callbacks: dict[
            int,
            tuple[
                Callable[[Any], None] | None,
                Callable[[Exception], None] | None,
                Callable[[int, str], None] | None,
            ],
        ] = {}
        self._signals = _TaskSignals()
        self._signals.progress.connect(self._on_progress, Qt.ConnectionType.QueuedConnection)
        self._signals.finished.connect(self._on_finished, Qt.ConnectionType.QueuedConnection)

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active_handles)

    @property
    def is_closed(self) -> bool:
        with self._lock:
            return self._closed

    def submit(
        self,
        key: str,
        fn: Callable[[threading.Event, Callable[[int, str], None]], T],
        *,
        on_success: Callable[[T], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        on_progress: Callable[[int, str], None] | None = None,
        dedupe_mode: DedupeMode = "cancel_previous",
    ) -> TaskHandle | None:
        """Submit a non-DB background job.

        Returns ``None`` if shutting down/closed or rejected due to duplicate key.
        """
        with self._lock:
            if self._shutting_down or self._closed:
                logger.info("task_runner.rejected_shutdown", key=key)
                return None

            existing_for_key = [h for h in self._active_handles.values() if h.key == key]
            if dedupe_mode == "reject_if_running" and existing_for_key:
                return None
            if dedupe_mode == "cancel_previous":
                for h in existing_for_key:
                    h.cancel()

            self._next_id += 1
            task_id = self._next_id
            self._latest_id_by_key[key] = task_id
            cancel_event = threading.Event()
            handle = TaskHandle(key, task_id, cancel_event)
            self._active_handles[task_id] = handle
            self._callbacks[task_id] = (
                on_success,  # type: ignore[assignment]
                on_error,
                on_progress,
            )
            count = len(self._active_handles)

        self.active_count_changed.emit(count)
        self._pool.start(
            _TaskRunnable(
                key=key,
                task_id=task_id,
                fn=fn,
                cancel_event=cancel_event,
                signals=self._signals,
            )
        )
        return handle

    def _on_progress(self, key: str, task_id: int, percent: int, message: str) -> None:
        with self._lock:
            if self._shutting_down or self._closed:
                return
            cbs = self._callbacks.get(task_id)
            latest = self._latest_id_by_key.get(key, task_id)
        if cbs is None or cbs[2] is None or task_id < latest:
            return
        cbs[2](percent, message)

    def _on_finished(
        self,
        key: str,
        task_id: int,
        result: object,
        error: object,
    ) -> None:
        with self._lock:
            handle = self._active_handles.pop(task_id, None)
            cbs = self._callbacks.pop(task_id, (None, None, None))
            latest = self._latest_id_by_key.get(key, task_id)
            stopped = self._shutting_down or self._closed
            count = len(self._active_handles)

        self.active_count_changed.emit(count)

        if stopped or (handle is not None and handle.is_cancelled):
            return
        if isinstance(error, TaskCancelledError):
            return
        if task_id < latest and cbs[0] is not None:
            # Guard superseded cancel_previous tasks cleanly.
            return

        on_success, on_error, _on_progress = cbs
        if isinstance(error, Exception):
            if on_error is not None:
                on_error(error)
            return
        if on_success is not None:
            on_success(result)

    def drain(self, timeout_ms: int = 5000) -> bool:
        """Non-destructively pause, cancel pending work, and wait for active jobs.

        Leaves the runner resumable via ``resume()`` if the user aborts window close.
        """
        with self._lock:
            if self._closed:
                return True
            self._shutting_down = True
            handles = list(self._active_handles.values())
            self._callbacks.clear()

        for handle in handles:
            handle.cancel()

        self._pool.clear()
        drained = self._pool.waitForDone(max(0, int(timeout_ms)))

        with self._lock:
            self._active_handles.clear()

        self.active_count_changed.emit(0)
        logger.info("task_runner.drained", drained=drained)
        return drained

    def resume(self) -> bool:
        """Resume accepting tasks after a non-destructive ``drain()``."""
        with self._lock:
            if self._closed:
                return False
            self._shutting_down = False
            return True

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """Cooperatively cancel, drain, and permanently close this runner."""
        with self._lock:
            if self._closed:
                return True
        drained = self.drain(timeout_ms=timeout_ms)
        with self._lock:
            self._active_handles.clear()
            self._closed = True
        logger.info("task_runner.shutdown", drained=drained)
        return drained
