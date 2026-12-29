"""Tests for B2 TaskRunner execution, progress, cancellation, deduplication, and shutdown."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import QCoreApplication

from gramcred.presentation.design_system.task_runner import TaskRunner

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytestqt.qtbot import QtBot


@pytest.mark.unit
class TestTaskRunner:
    """Verify non-DB background runner behavior."""

    def test_success_and_progress_reporting(self, qtbot: QtBot) -> None:
        runner = TaskRunner(max_workers=2)
        progress_log: list[tuple[int, str]] = []
        results: list[str] = []

        def _work(
            cancel: threading.Event,
            progress: Callable[[int, str], None],
        ) -> str:
            assert not cancel.is_set()
            progress(25, "Reading")
            progress(100, "Done")
            return "sha256-ok"

        runner.submit(
            "hash",
            _work,
            on_success=results.append,
            on_progress=lambda pct, msg: progress_log.append((pct, msg)),
        )
        qtbot.waitUntil(lambda: results == ["sha256-ok"], timeout=5000)
        assert (25, "Reading") in progress_log
        assert (100, "Done") in progress_log
        assert runner.shutdown() is True

    def test_error_propagation_and_reject_if_running(self, qtbot: QtBot) -> None:
        runner = TaskRunner(max_workers=2)
        gate = threading.Event()
        errors: list[Exception] = []

        h1 = runner.submit(
            "dup",
            lambda _c, _p: gate.wait(timeout=1.0),
            dedupe_mode="reject_if_running",
        )
        h2 = runner.submit(
            "dup",
            lambda _c, _p: True,
            dedupe_mode="reject_if_running",
        )
        assert h1 is not None
        assert h2 is None
        gate.set()
        qtbot.waitUntil(lambda: runner.active_count == 0, timeout=5000)

        def _fail(_c: threading.Event, _p: Callable[[int, str], None]) -> str:
            raise RuntimeError("io boom")

        runner.submit("err", _fail, on_error=errors.append)
        qtbot.waitUntil(lambda: len(errors) == 1, timeout=5000)
        assert "io boom" in str(errors[0])
        assert runner.shutdown() is True

    def test_cooperative_cancellation_and_shutdown(self, qtbot: QtBot) -> None:
        del qtbot
        runner = TaskRunner(max_workers=2)
        started = threading.Event()
        exited_cleanly = threading.Event()
        callbacks_called: list[object] = []

        def _long_job(cancel: threading.Event, _p: Callable[[int, str], None]) -> str:
            started.set()
            while not cancel.is_set():
                time.sleep(0.01)
            exited_cleanly.set()
            return "cancelled"

        runner.submit("long", _long_job, on_success=callbacks_called.append)
        assert started.wait(timeout=2.0)

        drained = runner.shutdown(timeout_ms=2000)
        QCoreApplication.processEvents()

        assert drained is True
        assert exited_cleanly.is_set()
        assert callbacks_called == []
        assert runner.is_closed
        assert runner.submit("after", lambda _c, _p: 1) is None
