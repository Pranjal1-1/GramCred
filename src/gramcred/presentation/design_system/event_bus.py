"""Lightweight typed application event bus for targeted lazy UI invalidation.

Keeps screens synchronized after mutations without eager full-app refreshes,
memory leaks from retained widget references, or infinite refresh storms.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

from PySide6.QtCore import QObject, Signal

if TYPE_CHECKING:
    from collections.abc import Callable

E = TypeVar("E", bound="AppEvent")


@dataclass(frozen=True)
class AppEvent:
    """Base class for typed application-level invalidation events."""

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        """Return a stable key used to collapse duplicate events within one dispatch."""
        return (type(self), "")


@dataclass(frozen=True)
class EnterpriseCreated(AppEvent):
    enterprise_id: str

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), self.enterprise_id)


@dataclass(frozen=True)
class EnterpriseUpdated(AppEvent):
    enterprise_id: str

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), self.enterprise_id)


@dataclass(frozen=True)
class TransactionRecorded(AppEvent):
    enterprise_id: str
    transaction_id: str = ""

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), f"{self.enterprise_id}:{self.transaction_id}")


@dataclass(frozen=True)
class TransactionReversed(AppEvent):
    enterprise_id: str
    transaction_id: str

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), f"{self.enterprise_id}:{self.transaction_id}")


@dataclass(frozen=True)
class ForecastCreated(AppEvent):
    enterprise_id: str
    run_id: str = ""

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), f"{self.enterprise_id}:{self.run_id}")


@dataclass(frozen=True)
class RiskAssessmentCompleted(AppEvent):
    enterprise_id: str
    assessment_id: str = ""

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), f"{self.enterprise_id}:{self.assessment_id}")


@dataclass(frozen=True)
class DocumentAdded(AppEvent):
    enterprise_id: str
    document_id: str = ""

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), f"{self.enterprise_id}:{self.document_id}")


@dataclass(frozen=True)
class ReportGenerated(AppEvent):
    report_id: str = ""

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), self.report_id)


@dataclass(frozen=True)
class SettingsUpdated(AppEvent):
    setting_key: str

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), self.setting_key)


@dataclass(frozen=True)
class VaultStateChanged(AppEvent):
    ok: bool
    message: str = ""

    def dedupe_key(self) -> tuple[type[AppEvent], str]:
        return (type(self), f"{self.ok}:{self.message}")


# Maps each event type to the sidebar page keys whose displayed data may be stale.
EVENT_PAGE_INVALIDATIONS: dict[type[AppEvent], frozenset[str]] = {
    EnterpriseCreated: frozenset({"dashboard", "enterprises", "financials", "forecasting", "risk", "analytics", "documents", "ai"}),
    EnterpriseUpdated: frozenset({"dashboard", "enterprises", "financials", "forecasting", "risk", "analytics", "documents", "ai"}),
    TransactionRecorded: frozenset({"dashboard", "enterprises", "financials", "forecasting", "risk", "analytics", "reports"}),
    TransactionReversed: frozenset({"dashboard", "enterprises", "financials", "forecasting", "risk", "analytics", "reports"}),
    ForecastCreated: frozenset({"dashboard", "enterprises", "forecasting"}),
    RiskAssessmentCompleted: frozenset({"dashboard", "enterprises", "risk", "reports"}),
    DocumentAdded: frozenset({"enterprises", "documents"}),
    ReportGenerated: frozenset({"reports", "admin"}),
    SettingsUpdated: frozenset({"settings"}),
    VaultStateChanged: frozenset({"admin"}),
}


@dataclass(frozen=True)
class Subscription:
    """Opaque handle representing one registered ``AppEventBus`` callback."""

    token: int
    event_type: type[AppEvent]
    owner_id: int | None


class AppEventBus(QObject):
    """In-process typed event bus with owner-scoped auto-cleanup and loop protection."""

    event_published = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._next_token = 0
        self._handlers: dict[int, tuple[type[AppEvent], Callable[[AppEvent], None], int | None]] = {}
        self._owner_tokens: dict[int, set[int]] = {}
        self._owner_hooks: set[int] = set()
        self._dispatch_depth = 0
        self._seen_in_dispatch: set[tuple[type[AppEvent], str]] = set()

    @property
    def subscription_count(self) -> int:
        return len(self._handlers)

    def subscribe(
        self,
        event_type: type[E],
        callback: Callable[[E], None],
        *,
        owner: QObject | None = None,
    ) -> Subscription:
        """Subscribe ``callback`` to ``event_type`` (including subclasses).

        When ``owner`` is a ``QObject``, the subscription is automatically removed
        when ``owner.destroyed`` fires so widgets cannot leak.
        """
        self._next_token += 1
        token = self._next_token
        owner_id = id(owner) if owner is not None else None
        self._handlers[token] = (event_type, callback, owner_id)  # type: ignore[assignment]
        if owner is not None and owner_id is not None:
            self._owner_tokens.setdefault(owner_id, set()).add(token)
            if owner_id not in self._owner_hooks:
                self._owner_hooks.add(owner_id)
                owner.destroyed.connect(lambda _obj=None, oid=owner_id: self._cleanup_owner_id(oid))
        return Subscription(token=token, event_type=event_type, owner_id=owner_id)

    def unsubscribe(self, sub: Subscription) -> None:
        """Remove a specific subscription."""
        entry = self._handlers.pop(sub.token, None)
        if entry is not None and entry[2] is not None:
            tokens = self._owner_tokens.get(entry[2])
            if tokens is not None:
                tokens.discard(sub.token)
                if not tokens:
                    self._owner_tokens.pop(entry[2], None)

    def unsubscribe_owner(self, owner: QObject) -> None:
        """Remove all subscriptions registered with ``owner``."""
        self._cleanup_owner_id(id(owner))

    def _cleanup_owner_id(self, owner_id: int) -> None:
        tokens = self._owner_tokens.pop(owner_id, set())
        self._owner_hooks.discard(owner_id)
        for token in tokens:
            self._handlers.pop(token, None)

    def publish(self, event: AppEvent) -> bool:
        """Publish ``event`` with duplicate-within-dispatch suppression.

        Returns ``True`` if dispatched, ``False`` if suppressed as a duplicate
        inside the active dispatch cycle.
        """
        key = event.dedupe_key()
        if self._dispatch_depth > 0 and key in self._seen_in_dispatch:
            return False

        self._dispatch_depth += 1
        self._seen_in_dispatch.add(key)
        try:
            self.event_published.emit(event)
            snapshot = list(self._handlers.values())
            for event_type, callback, _owner_id in snapshot:
                if isinstance(event, event_type):
                    callback(event)
        finally:
            self._dispatch_depth -= 1
            if self._dispatch_depth == 0:
                self._seen_in_dispatch.clear()
        return True
