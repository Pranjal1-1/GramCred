"""Focused C1 tests for PageRegistry, lazy binding, lazy themes, and drain/resume lifecycle."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QMessageBox, QStackedWidget, QWidget

from gramcred.presentation.design_system import DARK_PALETTE, LIGHT_PALETTE, ThemeEngine, ThemeMode
from gramcred.presentation.design_system.db_executor import DbExecutor, ExecutorState
from gramcred.presentation.design_system.task_runner import TaskRunner
from gramcred.presentation.main_window import MainWindow
from gramcred.presentation.shell_router import PageRegistry, PageSpec

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from gramcred.infrastructure.config import AppConfig


@pytest.mark.ui
class TestPageRegistry:
    """Verify unique registration, lazy binding, dirty refresh, lazy themes, and error safety."""

    def test_duplicate_key_rejected_and_instances_preserved(self, qtbot: QtBot) -> None:
        stack = QStackedWidget()
        qtbot.addWidget(stack)
        registry = PageRegistry(stack, initial_palette=LIGHT_PALETTE)
        w1 = QWidget()
        registry.register(PageSpec(key="home", widget=w1))
        with pytest.raises(ValueError, match="Duplicate"):
            registry.register(PageSpec(key="home", widget=QWidget()))

        navigated, err = registry.activate("home")
        assert navigated is True and err is None
        assert stack.currentWidget() is w1

        missing, err_missing = registry.activate("nonexistent")
        assert missing is False and err_missing is None

    def test_lazy_first_visit_binding_and_dirty_refresh(self, qtbot: QtBot) -> None:
        stack = QStackedWidget()
        qtbot.addWidget(stack)
        registry = PageRegistry(stack, initial_palette=LIGHT_PALETTE)
        counts = {"dash_bind": 0, "dash_ref": 0, "fin_bind": 0, "fin_ref": 0}

        registry.register(
            PageSpec(
                key="dash",
                widget=QWidget(),
                bind_fn=lambda: counts.__setitem__("dash_bind", counts["dash_bind"] + 1),
                refresh_fn=lambda: counts.__setitem__("dash_ref", counts["dash_ref"] + 1),
                eager_bind=True,
            )
        )
        registry.register(
            PageSpec(
                key="fin",
                widget=QWidget(),
                bind_fn=lambda: counts.__setitem__("fin_bind", counts["fin_bind"] + 1),
                refresh_fn=lambda: counts.__setitem__("fin_ref", counts["fin_ref"] + 1),
            )
        )
        registry.activate("dash")
        errors = registry.attach_context(eager_bind=False)
        assert errors == []
        assert counts == {"dash_bind": 1, "dash_ref": 0, "fin_bind": 0, "fin_ref": 0}

        # Marking an unbound page dirty does not trigger premature refresh.
        registry.mark_dirty(["fin"])
        assert "fin" not in registry.dirty_pages

        # First visit binds once, never calls refresh simultaneously.
        registry.activate("fin")
        assert counts == {"dash_bind": 1, "dash_ref": 0, "fin_bind": 1, "fin_ref": 0}

        # Repeated visit without dirty flag does NOT re-bind or refresh.
        registry.activate("dash")
        registry.activate("fin")
        assert counts == {"dash_bind": 1, "dash_ref": 0, "fin_bind": 1, "fin_ref": 0}

        # Marking bound hidden page dirty triggers exactly one refresh on next visit.
        registry.mark_dirty(["dash"])
        assert "dash" in registry.dirty_pages
        registry.activate("dash")
        assert "dash" not in registry.dirty_pages
        assert counts == {"dash_bind": 1, "dash_ref": 1, "fin_bind": 1, "fin_ref": 0}

    def test_lazy_theme_propagation_and_error_isolation(self, qtbot: QtBot) -> None:
        stack = QStackedWidget()
        qtbot.addWidget(stack)
        registry = PageRegistry(stack, initial_palette=LIGHT_PALETTE)
        applied: dict[str, list[object]] = {"a": [], "b": []}

        registry.register(
            PageSpec(
                key="a",
                widget=QWidget(),
                theme_fn=lambda p: applied["a"].append(p),
            )
        )
        registry.register(
            PageSpec(
                key="b",
                widget=QWidget(),
                bind_fn=lambda: (_ for _ in ()).throw(RuntimeError("boom")),
                theme_fn=lambda p: applied["b"].append(p),
            )
        )
        registry.activate("a")
        registry.attach_context()
        registry.apply_theme(DARK_PALETTE)

        # Active page updates immediately; hidden page deferred.
        assert applied["a"][-1] is DARK_PALETTE
        assert applied["b"][-1] is LIGHT_PALETTE
        assert "b" in registry.dirty_themes

        # Activating b applies deferred DARK_PALETTE and isolates bind RuntimeError safely.
        navigated, err = registry.activate("b")
        assert navigated is True
        assert isinstance(err, RuntimeError)
        assert applied["b"][-1] is DARK_PALETTE
        assert "b" not in registry.dirty_themes


@pytest.mark.ui
class TestExecutorDrainAndCloseRecovery:
    """Verify non-destructive drain/resume semantics and MainWindow close-error recovery."""

    def test_db_executor_and_task_runner_drain_resume_and_shutdown(
        self, qtbot: QtBot
    ) -> None:
        db = DbExecutor()
        tr = TaskRunner(max_workers=2)
        seen: list[str] = []

        assert db.drain(timeout_ms=1000) is True
        assert db.state == ExecutorState.PAUSED
        assert db.submit("blocked", lambda: "nope") is None
        assert db.resume() is True
        assert db.state == ExecutorState.RUNNING
        db.submit("ok", lambda: "db-ok", on_success=seen.append)
        qtbot.waitUntil(lambda: "db-ok" in seen, timeout=3000)

        assert tr.drain(timeout_ms=1000) is True
        assert tr.submit("blocked", lambda _c, _p: "nope") is None
        assert tr.resume() is True
        tr.submit("ok", lambda _c, _p: "tr-ok", on_success=seen.append)
        qtbot.waitUntil(lambda: "tr-ok" in seen, timeout=3000)

        assert db.shutdown() is True
        assert db.resume() is False
        assert tr.shutdown() is True
        assert tr.resume() is False

    def test_main_window_keeps_executors_usable_when_flush_fails_and_user_cancels_close(
        self,
        qtbot: QtBot,
        test_config: AppConfig,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        window = MainWindow(config=test_config, theme=ThemeEngine(mode=ThemeMode.LIGHT))
        qtbot.addWidget(window)
        flush_calls = 0

        def _failing_flush() -> bool:
            nonlocal flush_calls
            flush_calls += 1
            if flush_calls == 1:
                raise RuntimeError("disk full")
            return True

        window.set_vault_flush_callback(_failing_flush)
        monkeypatch.setattr(QMessageBox, "warning", lambda *a, **kw: QMessageBox.StandardButton.Yes)

        ev1 = QCloseEvent()
        window.closeEvent(ev1)
        assert not ev1.isAccepted()
        assert window._db_executor.state == ExecutorState.RUNNING
        assert not window._task_runner.is_closed

        # Verify executors actually still execute tasks after flush-failure recovery!
        res: list[int] = []
        window._db_executor.submit("after-recover", lambda: 7, on_success=res.append)
        qtbot.waitUntil(lambda: res == [7], timeout=3000)

        # Second close succeeds and permanently shuts down both executors.
        ev2 = QCloseEvent()
        window.closeEvent(ev2)
        assert ev2.isAccepted()
        assert window._db_executor.state == ExecutorState.CLOSED
        assert window._task_runner.is_closed
