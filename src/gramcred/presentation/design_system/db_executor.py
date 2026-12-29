"""Serialized single-lane database executor for GramCred's live SQLite vault.

GramCred stores its live SQLite database inside a private ``:memory:`` connection
owned by ``EncryptedDatabaseVault``. Separate worker-owned connections cannot
open the encrypted container without decrypting stale duplicate copies.

``DbExecutor`` therefore enforces:
- Strictly ONE concurrent DB worker (dedicated ``QThreadPool(maxThreadCount=1)``).
- Per-connection lock acquisition (``get_connection_lock(conn)``) around every job.
- Immutable results delivered over ``Qt.ConnectionType.QueuedConnection`` signals.
- Cooperative pre-execution cancellation (never interrupts an active transaction).
- Explicit ordered shutdown: reject new jobs -> cancel queued -> wait for active
  job -> mark closed -> suppress late deliveries before ``vault.close(save=True)``.
"""

from __future__ import annotations

import threading
from enum import Enum
from typing import TYPE_CHECKING, Any, TypeVar

import structlog
from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal

from gramcred.infrastructure.database.engine import get_connection_lock

if TYPE_CHECKING:
    import sqlite3
    from collections.abc import Callable

logger = structlog.get_logger("gramcred.ui.db_executor")

T = TypeVar("T")


class ExecutorState(Enum):
    """Lifecycle states of ``DbExecutor``."""

    RUNNING = "running"
    PAUSED = "paused"
    SHUTTING_DOWN = "shutting_down"
    CLOSED = "closed"


class DbTaskCancelledError(RuntimeError):
    """Raised internally when a queued DB job is cancelled prior to execution."""


class DbTaskHandle:
    """Handle returned for each submitted DB task supporting cooperative cancellation."""

    def __init__(self, key: str, generation: int, cancel_event: threading.Event) -> None:
        self._key = key
        self._generation = generation
        self._cancel_event = cancel_event

    @property
    def key(self) -> str:
        return self._key

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def cancel(self) -> None:
        """Request cooperative cancellation (only skips execution if not yet started)."""
        self._cancel_event.set()


class _DbSignals(QObject):
    """Queued signal bridge delivering immutable DB outcomes to the GUI thread."""

    finished = Signal(str, int, object, object)  # key, generation, result, error


class _DbRunnable(QRunnable):
    """Single-lane SQLite task runnable. Never touches QWidget."""

    def __init__(
        self,
        *,
        key: str,
        generation: int,
        fn: Callable[[], Any],
        conn: sqlite3.Connection | None,
        cancel_event: threading.Event,
        signals: _DbSignals,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._key = key
        self._generation = generation
        self._fn = fn
        self._conn = conn
        self._cancel_event = cancel_event
        self._signals = signals

    def run(self) -> None:
        if self._cancel_event.is_set():
            self._signals.finished.emit(self._key, self._generation, None, DbTaskCancelledError("Cancelled"))
            return
        try:
            if self._conn is not None:
                with get_connection_lock(self._conn):
                    if self._cancel_event.is_set():
                        raise DbTaskCancelledError("Cancelled before acquiring execution slot")
                    result = self._fn()
            else:
                result = self._fn()
        except DbTaskCancelledError as exc:
            self._signals.finished.emit(self._key, self._generation, None, exc)
            return
        except Exception as exc:
            logger.warning("db_executor.task_failed", key=self._key, error_type=type(exc).__name__)
            self._signals.finished.emit(self._key, self._generation, None, exc)
            return
        self._signals.finished.emit(self._key, self._generation, result, None)


class DbExecutor(QObject):
    """Single-lane serialized executor bound to GramCred's live SQLite connection."""

    busy_changed = Signal(bool)

    def __init__(
        self,
        conn: sqlite3.Connection | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._conn = conn
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._lock = threading.Lock()
        self._state = ExecutorState.RUNNING
        self._generations: dict[str, int] = {}
        self._active_handles: dict[tuple[str, int], DbTaskHandle] = {}
        self._callbacks: dict[
            tuple[str, int],
            tuple[Callable[[Any], None] | None, Callable[[Exception], None] | None],
        ] = {}
        self._signals = _DbSignals()
        self._signals.finished.connect(self._on_finished, Qt.ConnectionType.QueuedConnection)

    @property
    def state(self) -> ExecutorState:
        with self._lock:
            return self._state

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return bool(self._active_handles)

    @property
    def max_thread_count(self) -> int:
        return self._pool.maxThreadCount()

    def attach_connection(self, conn: sqlite3.Connection | None) -> None:
        """Bind or clear the live SQLite connection owned by the vault."""
        with self._lock:
            if self._state != ExecutorState.RUNNING:
                self._conn = None
                return
            self._conn = conn

    def submit(
        self,
        key: str,
        fn: Callable[[], T],
        *,
        on_success: Callable[[T], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        supersede_previous: bool = True,
    ) -> DbTaskHandle | None:
        """Queue a serialized DB task. Returns ``None`` when shutting down or closed."""
        with self._lock:
            if self._state != ExecutorState.RUNNING:
                logger.info("db_executor.rejected_shutdown", key=key)
                return None

            gen = self._generations.get(key, 0) + 1
            self._generations[key] = gen
            if supersede_previous:
                for (hk, hg), handle in list(self._active_handles.items()):
                    if hk == key and hg < gen:
                        handle.cancel()

            cancel_event = threading.Event()
            handle = DbTaskHandle(key, gen, cancel_event)
            self._active_handles[(key, gen)] = handle
            self._callbacks[(key, gen)] = (
                on_success,  # type: ignore[assignment]
                on_error,
            )
            conn = self._conn
            was_empty = len(self._active_handles) == 1

        if was_empty:
            self.busy_changed.emit(True)

        runnable = _DbRunnable(
            key=key,
            generation=gen,
            fn=fn,
            conn=conn,
            cancel_event=cancel_event,
            signals=self._signals,
        )
        self._pool.start(runnable)
        return handle

    def _on_finished(
        self,
        key: str,
        generation: int,
        result: object,
        error: object,
    ) -> None:
        with self._lock:
            self._active_handles.pop((key, generation), None)
            on_success, on_error = self._callbacks.pop((key, generation), (None, None))
            latest = self._generations.get(key, generation)
            closed = self._state != ExecutorState.RUNNING
            is_empty = not self._active_handles

        if is_empty:
            self.busy_changed.emit(False)

        if closed or generation < latest or isinstance(error, DbTaskCancelledError):
            return

        if isinstance(error, Exception):
            if on_error is not None:
                on_error(error)
            return

        if on_success is not None:
            on_success(result)

    def drain(self, timeout_ms: int = 5000) -> bool:
        """Non-destructively pause, cancel pending work, and wait for active jobs.

        Keeps the SQLite connection intact and transitions to ``PAUSED`` so
        ``resume()`` can restore normal operation if a subsequent vault flush
        fails and the user elects to keep GramCred open.
        """
        with self._lock:
            if self._state == ExecutorState.CLOSED:
                return True
            self._state = ExecutorState.SHUTTING_DOWN
            handles = list(self._active_handles.values())
            self._callbacks.clear()

        for handle in handles:
            handle.cancel()

        self._pool.clear()
        drained = self._pool.waitForDone(max(0, int(timeout_ms)))

        with self._lock:
            self._active_handles.clear()
            if self._state != ExecutorState.CLOSED:
                self._state = ExecutorState.PAUSED

        self.busy_changed.emit(False)
        logger.info("db_executor.drained", drained=drained)
        return drained

    def resume(self) -> bool:
        """Resume accepting tasks after a non-destructive ``drain()``.

        Returns ``True`` if transitioned back to ``RUNNING``, ``False`` if closed.
        """
        with self._lock:
            if self._state == ExecutorState.CLOSED:
                return False
            self._state = ExecutorState.RUNNING
            return True

    def shutdown(self, timeout_ms: int = 5000) -> bool:
        """Ordered permanent shutdown before closing the encrypted database vault.

        1. Drain active/queued work safely.
        2. Transition permanently to CLOSED and clear connection reference.
        """
        with self._lock:
            if self._state == ExecutorState.CLOSED:
                return True
        drained = self.drain(timeout_ms=timeout_ms)
        with self._lock:
            self._active_handles.clear()
            self._conn = None
            self._state = ExecutorState.CLOSED
        logger.info("db_executor.shutdown", drained=drained)
        return drained
