"""Tests for B3 AppEventBus delivery, cleanup, deduplication, and lazy invalidation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject

from gramcred.presentation.design_system.event_bus import (
    EVENT_PAGE_INVALIDATIONS,
    AppEventBus,
    EnterpriseCreated,
    TransactionRecorded,
)

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


@pytest.mark.unit
class TestAppEventBus:
    """Verify typed events, owner cleanup, and storm/re-entrancy protection."""

    def test_delivery_and_unsubscribe(self) -> None:
        bus = AppEventBus()
        seen: list[str] = []

        sub = bus.subscribe(
            TransactionRecorded,
            lambda ev: seen.append(f"{ev.enterprise_id}:{ev.transaction_id}"),
        )
        assert bus.publish(TransactionRecorded("ent-1", "tx-1")) is True
        assert bus.publish(EnterpriseCreated("ent-1")) is True
        assert seen == ["ent-1:tx-1"]

        bus.unsubscribe(sub)
        assert bus.subscription_count == 0
        bus.publish(TransactionRecorded("ent-1", "tx-2"))
        assert seen == ["ent-1:tx-1"]

    def test_owner_destroyed_auto_unsubscribes(self, qtbot: QtBot) -> None:
        del qtbot
        bus = AppEventBus()
        owner = QObject()
        received: list[str] = []
        bus.subscribe(EnterpriseCreated, lambda ev: received.append(ev.enterprise_id), owner=owner)
        assert bus.subscription_count == 1

        owner.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QCoreApplication.processEvents()
        assert bus.subscription_count == 0

        bus.publish(EnterpriseCreated("ent-99"))
        assert received == []

    def test_reentrant_duplicate_event_is_suppressed(self) -> None:
        bus = AppEventBus()
        calls = 0

        def _handler(ev: TransactionRecorded) -> None:
            nonlocal calls
            calls += 1
            # Re-publishing the exact same event must NOT loop infinitely!
            assert bus.publish(ev) is False

        bus.subscribe(TransactionRecorded, _handler)
        assert bus.publish(TransactionRecorded("ent-1", "tx-1")) is True
        assert calls == 1

    def test_page_invalidation_mapping_covers_financial_pages(self) -> None:
        affected = EVENT_PAGE_INVALIDATIONS[TransactionRecorded]
        assert {"dashboard", "financials", "analytics", "forecasting", "risk"}.issubset(affected)
