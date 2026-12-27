"""Tests for B1 DbExecutor serialized execution, safety, cancellation, and shutdown."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import QCoreApplication

from gramcred.infrastructure.database.engine import connection_read, create_engine, transaction
from gramcred.presentation.design_system.db_executor import (
    DbExecutor,
    ExecutorState,
)

if TYPE_CHECKING:
    from pathlib import Path

    from pytestqt.qtbot import QtBot


@pytest.mark.unit
class TestDbExecutor:
    """Verify single-lane SQLite serialization, locking, cancellation, and shutdown."""

    def test_serializes_concurrent_submissions(self, qtbot: QtBot, tmp_path: Path) -> None:
        conn = create_engine(tmp_path / "exec.db")
        conn.execute("CREATE TABLE log (seq INTEGER PRIMARY KEY AUTOINCREMENT, tag TEXT)")
        conn.commit()
        executor = DbExecutor(conn)
        assert executor.max_thread_count == 1

        max_overlap = 0
        in_flight = 0
        guard = threading.Lock()
        results: list[str] = []

        def _work(tag: str) -> str:
            nonlocal in_flight, max_overlap
            with guard:
                in_flight += 1
                max_overlap = max(max_overlap, in_flight)
            time.sleep(0.015)
            with transaction(conn):
                conn.execute("INSERT INTO log (tag) VALUES (?)", (tag,))
            with guard:
                in_flight -= 1
            return tag

        for i in range(6):
            handle = executor.submit(
                f"job-{i}",
                lambda idx=i: _work(f"t{idx}"),  # type: ignore[misc]
                on_success=results.append,
                supersede_previous=False,
            )
            assert handle is not None

        qtbot.waitUntil(lambda: len(results) == 6, timeout=5000)
        assert max_overlap == 1
        assert len(results) == 6
        with connection_read(conn):
            row = conn.execute("SELECT COUNT(*) FROM log").fetchone()
        assert int(row[0]) == 6

        assert executor.shutdown(timeout_ms=2000) is True
        assert executor.state == ExecutorState.CLOSED
        assert executor.submit("after", lambda: 1) is None
        conn.close()

    def test_supersedes_stale_queued_results_and_propagates_errors(
        self, qtbot: QtBot
    ) -> None:
        executor = DbExecutor()
        gate = threading.Event()
        seen: list[str] = []
        errors: list[Exception] = []

        def _slow() -> str:
            gate.wait(timeout=1.0)
            return "stale"

        executor.submit("filter", _slow, on_success=seen.append)
        executor.submit("filter", lambda: "fresh", on_success=seen.append)
        gate.set()

        qtbot.waitUntil(lambda: "fresh" in seen, timeout=5000)
        QCoreApplication.processEvents()
        assert seen == ["fresh"]

        def _boom() -> str:
            raise ValueError("bad query")

        executor.submit("err", _boom, on_error=errors.append)
        qtbot.waitUntil(lambda: len(errors) == 1, timeout=5000)
        assert isinstance(errors[0], ValueError)
        assert "bad query" in str(errors[0])
        assert executor.shutdown() is True

    def test_shutdown_drains_active_transaction_and_drops_post_close_results(
        self, qtbot: QtBot, tmp_path: Path
    ) -> None:
        del qtbot
        conn = create_engine(tmp_path / "drain.db")
        conn.execute("CREATE TABLE t (v INTEGER)")
        conn.commit()
        executor = DbExecutor(conn)
        started = threading.Event()
        committed = threading.Event()
        delivered: list[int] = []

        def _active_tx() -> int:
            started.set()
            with transaction(conn):
                time.sleep(0.08)
                conn.execute("INSERT INTO t (v) VALUES (42)")
            committed.set()
            return 42

        executor.submit("tx", _active_tx, on_success=delivered.append)
        executor.submit("queued", lambda: 99, on_success=delivered.append)
        assert started.wait(timeout=2.0)

        drained = executor.shutdown(timeout_ms=3000)
        QCoreApplication.processEvents()

        assert drained is True
        assert committed.is_set()
        assert executor.state == ExecutorState.CLOSED
        # Post-shutdown callbacks must NOT fire after vault-close boundary.
        assert delivered == []
        with connection_read(conn):
            row = conn.execute("SELECT v FROM t").fetchone()
        assert int(row[0]) == 42
        conn.close()
