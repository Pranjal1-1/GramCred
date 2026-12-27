"""AI Assistant page — Calm Precision Fintech conversational workspace.

Displays honest offline/model-unavailable indicators, explicit consent gate for
future cloud AI providers, advisory disclaimers on every assistant response,
RBAC denial feedback, and enterprise-isolated conversation history.
"""

from __future__ import annotations

import html
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from gramcred.domain.entities.ai import (
    ADVISORY_DISCLAIMER,
    CONTEXT_SCOPE_LABELS,
    AiContextScope,
    AiConversation,
    AiError,
    AiMessage,
    AiMessageRole,
    AiProviderStatus,
    AiProviderUnavailableError,
    CloudAiConsentRequiredError,
)
from gramcred.domain.entities.identity import AuthorizationError
from gramcred.presentation.design_system.components.page_header import PageHeader
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    SectionCard,
    StatusBadge,
)
from gramcred.presentation.design_system.formatters import (
    format_datetime_human,
    humanize_label,
)
from gramcred.presentation.design_system.tokens import (
    LIGHT_PALETTE,
    RADII,
    SPACING,
    TYPOGRAPHY,
    ColorPalette,
)
from gramcred.presentation.pages.knowledge import render_markdown_to_html

if TYPE_CHECKING:
    from gramcred.domain.entities.identity import AuthenticatedContext
    from gramcred.presentation.design_system.db_executor import DbExecutor
    from gramcred.presentation.services import AppServices


class AiAssistantPage(QWidget):
    """Advisory AI Assistant workspace grounded in authorized GramCred data."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._conversations: list[AiConversation] = []
        self._enterprise_names: dict[str, str] = {}
        self._active_conversation_id: str | None = None
        self._messages: list[AiMessage] = []
        self._db_executor: DbExecutor | None = None
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Re-apply theme-reactive banner colors, badges, and message bubble HTML."""
        self._palette = palette
        self._consent_banner.apply_theme(palette)
        self._style_static_banners()
        self._update_provider_banner()
        self._render_messages()

    def _style_static_banners(self) -> None:
        p = self._palette
        self._status_banner.setStyleSheet(
            f"QFrame#AiStatusBanner {{ border: 1px solid {p.border_subtle.hex()}; "
            f"border-radius: {RADII.lg}px; background-color: {p.surface.hex()}; }}"
        )
        self._provider_desc.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; color: {p.text_secondary.hex()};"
        )
        self._error_banner.setStyleSheet(
            f"color: {p.danger.hex()}; background-color: {p.danger_subtle.hex()}; "
            f"border: 1px solid {p.danger.with_alpha(90).css_rgba()}; "
            f"border-radius: {RADII.md}px; padding: 8px 12px; font-size: {TYPOGRAPHY.size_sm}px;"
        )
        self._loading_label.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; color: {p.primary.hex()}; font-style: italic;"
        )

    def bind(self, services: AppServices, actor: AuthenticatedContext) -> None:
        """Bind authenticated application services and load initial history/context."""
        self._services = services
        self._actor = actor
        self._populate_providers()
        self._populate_enterprises()
        self._refresh_conversations()
        self._update_provider_banner()

    def refresh(self) -> None:
        """Refresh enterprise selector, provider banner, and conversation history."""
        if self._services is None or self._actor is None:
            return
        self._populate_enterprises()
        self._refresh_conversations()
        self._update_provider_banner()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING.xl, SPACING.lg, SPACING.xl, SPACING.lg)
        layout.setSpacing(SPACING.md)

        header = PageHeader(
            title="AI Assistant",
            subtitle="Advisory financial assistant grounded in authorized GramCred records and offline guides",
        )
        self._new_btn = QPushButton("New Chat")
        self._new_btn.setObjectName("SecondaryButton")
        self._new_btn.clicked.connect(self._start_new_conversation)
        header.add_action(self._new_btn)

        self._clear_btn = QPushButton("Clear Conversation")
        self._clear_btn.setObjectName("SecondaryButton")
        self._clear_btn.clicked.connect(self._clear_conversation)
        header.add_action(self._clear_btn)
        layout.addWidget(header)

        # Provider Status & Advisory Privacy Banner
        self._status_banner = QFrame()
        self._status_banner.setObjectName("AiStatusBanner")
        self._status_banner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        banner_layout = QVBoxLayout(self._status_banner)
        banner_layout.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        banner_layout.setSpacing(SPACING.xs)

        banner_top = QHBoxLayout()
        banner_top.setSpacing(SPACING.sm)
        self._provider_badge = QLabel("Provider: Sign in required")
        self._provider_badge.setObjectName("AiProviderStatusLabel")
        self._provider_badge.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_sm}px; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        banner_top.addWidget(self._provider_badge)
        banner_top.addStretch()

        self._mode_pill = StatusBadge("Advisory Only - Human Review", tone="warning")
        banner_top.addWidget(self._mode_pill)
        banner_layout.addLayout(banner_top)

        self._provider_desc = QLabel(ADVISORY_DISCLAIMER)
        self._provider_desc.setWordWrap(True)
        banner_layout.addWidget(self._provider_desc)
        layout.addWidget(self._status_banner)

        # Controls card: Provider | Context Scope | Enterprise
        controls_card = QFrame()
        controls_card.setObjectName("SectionCard")
        controls_card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        controls_outer = QVBoxLayout(controls_card)
        controls_outer.setContentsMargins(SPACING.md, SPACING.sm, SPACING.md, SPACING.sm)
        controls_outer.setSpacing(SPACING.sm)

        controls_row = QHBoxLayout()
        controls_row.setSpacing(SPACING.sm)

        prov_lbl = QLabel("Provider:")
        prov_lbl.setObjectName("SecondaryLabel")
        controls_row.addWidget(prov_lbl)
        self._provider_combo = QComboBox()
        self._provider_combo.setObjectName("AiProviderCombo")
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        controls_row.addWidget(self._provider_combo, 2)

        scope_lbl = QLabel("Context:")
        scope_lbl.setObjectName("SecondaryLabel")
        controls_row.addWidget(scope_lbl)
        self._scope_combo = QComboBox()
        self._scope_combo.setObjectName("AiScopeCombo")
        for scope in AiContextScope:
            # Store plain string value explicitly; PySide6 marshals StrEnum as str.
            self._scope_combo.addItem(CONTEXT_SCOPE_LABELS[scope], scope.value)
        controls_row.addWidget(self._scope_combo, 1)

        ent_lbl = QLabel("Enterprise:")
        ent_lbl.setObjectName("SecondaryLabel")
        controls_row.addWidget(ent_lbl)
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setObjectName("AiEnterpriseCombo")
        self._enterprise_combo.addItem("All / General (No Enterprise)", "")
        self._enterprise_combo.currentIndexChanged.connect(self._on_enterprise_changed)
        controls_row.addWidget(self._enterprise_combo, 2)
        controls_outer.addLayout(controls_row)

        self._consent_banner = Banner(
            "External cloud AI requires explicit consent before any authorized context leaves this device.",
            tone="warning",
        )
        self._consent_banner.hide()
        controls_outer.addWidget(self._consent_banner)

        self._consent_checkbox = QCheckBox(
            "I explicitly consent to sending authorized context to the selected external cloud AI provider"
        )
        self._consent_checkbox.setObjectName("AiExternalConsentCheckbox")
        self._consent_checkbox.setChecked(False)
        self._consent_checkbox.hide()
        controls_outer.addWidget(self._consent_checkbox)
        layout.addWidget(controls_card)

        # Error / Loading banner
        self._error_banner = QLabel("")
        self._error_banner.setObjectName("AiErrorBanner")
        self._error_banner.setWordWrap(True)
        self._error_banner.hide()
        layout.addWidget(self._error_banner)

        self._loading_label = QLabel("Processing authorized context...")
        self._loading_label.setObjectName("AiLoadingLabel")
        self._loading_label.hide()
        layout.addWidget(self._loading_label)

        # Main splitter: Conversation History | Chat View + Composer
        splitter = QSplitter(Qt.Orientation.Horizontal)

        history_card = SectionCard("Conversation History")
        history_card.setMinimumWidth(260)

        self._history_filter_combo = QComboBox()
        self._history_filter_combo.setObjectName("AiHistoryFilterCombo")
        self._history_filter_combo.addItem("Selected Enterprise", "enterprise")
        self._history_filter_combo.addItem("All My Chats", "all")
        self._history_filter_combo.currentIndexChanged.connect(self._on_history_filter_changed)
        history_card.body_layout.addWidget(self._history_filter_combo)

        self._history_list = QListWidget()
        self._history_list.setObjectName("AiHistoryList")
        self._history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._history_list.setWordWrap(True)
        self._history_list.currentRowChanged.connect(self._on_conversation_selected)
        history_card.body_layout.addWidget(self._history_list, 1)

        self._history_hint = QLabel("Isolated per user and enterprise.")
        self._history_hint.setObjectName("MutedLabel")
        self._history_hint.setStyleSheet(f"font-size: {TYPOGRAPHY.size_xs}px;")
        history_card.body_layout.addWidget(self._history_hint)
        splitter.addWidget(history_card)

        chat_card = SectionCard()
        chat_card.setMinimumWidth(460)

        self._chat_view = QTextBrowser()
        self._chat_view.setObjectName("AiChatView")
        self._chat_view.setReadOnly(True)
        self._chat_view.setOpenExternalLinks(False)
        self._chat_view.setFrameShape(QFrame.Shape.NoFrame)
        chat_card.body_layout.addWidget(self._chat_view, 1)

        # Quick prompt shortcuts
        quick_row = QHBoxLayout()
        quick_row.setSpacing(SPACING.xs)
        for label, scope, prompt in (
            (
                "Explain Financials",
                AiContextScope.FINANCIAL_SUMMARY,
                "Explain the financial summary and cash flow.",
            ),
            (
                "Explain Forecast",
                AiContextScope.FORECAST,
                "Explain the latest cash-flow forecast and accuracy metrics.",
            ),
            (
                "Explain Risk",
                AiContextScope.RISK,
                "Explain the latest risk score, factors, and recommendations.",
            ),
            (
                "Help: Backups",
                AiContextScope.GENERAL,
                "How do encrypted backups and recovery keys work?",
            ),
        ):
            btn = QPushButton(label)
            btn.setObjectName("ChipButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(
                lambda checked=False, s=scope, p=prompt: self._apply_quick_prompt(s, p)
            )
            quick_row.addWidget(btn)
        quick_row.addStretch()
        chat_card.body_layout.addLayout(quick_row)

        # Prompt composer
        composer = QHBoxLayout()
        composer.setSpacing(SPACING.sm)
        self._prompt_input = QLineEdit()
        self._prompt_input.setObjectName("AiPromptInput")
        self._prompt_input.setPlaceholderText(
            "Ask about your enterprise financials, forecast, risk score, report, or how to use GramCred..."
        )
        self._prompt_input.returnPressed.connect(self._send_prompt)
        composer.addWidget(self._prompt_input, 1)

        self._send_btn = QPushButton("Send")
        self._send_btn.setObjectName("PrimaryButton")
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.clicked.connect(self._send_prompt)
        composer.addWidget(self._send_btn)
        chat_card.body_layout.addLayout(composer)

        splitter.addWidget(chat_card)
        splitter.setSizes([275, 810])
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, 1)

        self._style_static_banners()
        self._render_messages()

    def _populate_providers(self) -> None:
        if self._services is None:
            return
        self._provider_combo.blockSignals(True)
        self._provider_combo.clear()
        infos = self._services.ai.list_providers()
        active_id = self._services.ai.get_active_provider_info().provider_id
        selected_idx = 0
        for idx, info in enumerate(infos):
            self._provider_combo.addItem(info.display_name, info.provider_id)
            if info.provider_id == active_id:
                selected_idx = idx
        self._provider_combo.setCurrentIndex(selected_idx)
        self._provider_combo.blockSignals(False)

    def _populate_enterprises(self) -> None:
        if self._services is None or self._actor is None:
            return
        current_ent = str(self._enterprise_combo.currentData() or "")
        self._enterprise_combo.blockSignals(True)
        self._enterprise_combo.clear()
        self._enterprise_combo.addItem("All / General (No Enterprise)", "")
        self._enterprise_names.clear()
        try:
            enterprises = self._services.enterprises.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            enterprises = []
        selected_idx = 0
        for idx, ent in enumerate(enterprises, start=1):
            label = f"{ent.code} - {ent.name}"
            self._enterprise_names[ent.id] = label
            self._enterprise_combo.addItem(label, ent.id)
            if ent.id == current_ent:
                selected_idx = idx
        self._enterprise_combo.setCurrentIndex(selected_idx)
        self._enterprise_combo.blockSignals(False)

    def _selected_enterprise_id(self) -> str | None:
        raw = str(self._enterprise_combo.currentData() or "").strip()
        return raw or None

    def _selected_scope(self) -> AiContextScope:
        raw = str(self._scope_combo.currentData() or AiContextScope.GENERAL.value)
        return AiContextScope(raw)

    def _selected_provider_id(self) -> str | None:
        raw = str(self._provider_combo.currentData() or "").strip()
        return raw or None

    def _filter_by_enterprise(self) -> bool:
        return str(self._history_filter_combo.currentData() or "enterprise") != "all"

    def _on_provider_changed(self) -> None:
        if self._services is None:
            return
        pid = self._selected_provider_id()
        if pid is None:
            return
        try:
            self._services.ai.set_active_provider(pid)
        except AiError as exc:
            self._show_error(str(exc))
            return
        self._consent_checkbox.setChecked(False)
        self._clear_error()
        self._update_provider_banner()

    def _on_enterprise_changed(self) -> None:
        self._active_conversation_id = None
        self._messages = []
        self._clear_error()
        self._refresh_conversations()
        self._style_static_banners()
        self._render_messages()

    def _on_history_filter_changed(self) -> None:
        self._refresh_conversations()

    def _update_provider_banner(self) -> None:
        if self._services is None:
            return
        p = self._palette
        info = self._services.ai.get_active_provider_info()
        if info.status == AiProviderStatus.AVAILABLE:
            tag = "OFFLINE AVAILABLE" if info.is_offline else "ONLINE AVAILABLE"
            color = p.success.hex()
        elif info.status == AiProviderStatus.REQUIRES_CONSENT:
            tag = "REQUIRES CONSENT / NOT CONFIGURED"
            color = p.warning.hex()
        else:
            tag = "MODEL UNAVAILABLE"
            color = p.danger.hex()

        self._provider_badge.setText(f"{info.display_name} - [{tag}]")
        self._provider_badge.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_sm}px; font-weight: {TYPOGRAPHY.weight_semibold}; "
            f"color: {color};"
        )
        self._provider_desc.setText(f"{info.description}  {ADVISORY_DISCLAIMER}")
        self._consent_banner.setVisible(info.requires_consent)
        self._consent_checkbox.setVisible(info.requires_consent)

    def _refresh_conversations(self) -> None:
        if self._services is None or self._actor is None:
            return
        by_ent = self._filter_by_enterprise()
        ent_id = self._selected_enterprise_id()
        self._conversations = self._services.ai.list_conversations(
            self._actor,
            enterprise_id=ent_id,
            filter_by_enterprise=by_ent,
            limit=50,
        )
        self._history_list.blockSignals(True)
        self._history_list.clear()
        selected_row = -1
        for idx, conv in enumerate(self._conversations):
            sub_parts = [humanize_label(conv.context_scope.value)]
            if not by_ent:
                ent_tag = (
                    self._enterprise_names.get(conv.enterprise_id, conv.enterprise_id[:8])
                    if conv.enterprise_id
                    else "General"
                )
                sub_parts.append(ent_tag)
            item = QListWidgetItem(f"{conv.title}\n{' | '.join(sub_parts)}")
            item.setToolTip(
                f"Scope: {CONTEXT_SCOPE_LABELS[conv.context_scope]}\n"
                f"Updated: {format_datetime_human(conv.updated_at)}"
            )
            item.setData(Qt.ItemDataRole.UserRole, conv.id)
            self._history_list.addItem(item)
            if conv.id == self._active_conversation_id:
                selected_row = idx
        if selected_row >= 0:
            self._history_list.setCurrentRow(selected_row)
        self._history_list.blockSignals(False)

        if by_ent:
            self._history_hint.setText(
                f"{len(self._conversations)} chat(s) in selected scope."
            )
        else:
            self._history_hint.setText(
                f"{len(self._conversations)} total chat(s) for your account."
            )

    def _on_conversation_selected(self, row: int) -> None:
        if self._services is None or self._actor is None:
            return
        if not (0 <= row < len(self._conversations)):
            return
        conv = self._conversations[row]
        if not self._filter_by_enterprise() and conv.enterprise_id != self._selected_enterprise_id():
            # Sync enterprise selector when user picks a chat from "All My Chats".
            target = conv.enterprise_id or ""
            for idx in range(self._enterprise_combo.count()):
                if str(self._enterprise_combo.itemData(idx) or "") == target:
                    self._enterprise_combo.blockSignals(True)
                    self._enterprise_combo.setCurrentIndex(idx)
                    self._enterprise_combo.blockSignals(False)
                    break

        self._active_conversation_id = conv.id
        self._clear_error()
        try:
            self._messages = self._services.ai.get_messages(
                self._actor,
                conv.id,
                enterprise_id=conv.enterprise_id,
            )
        except (ValueError, AuthorizationError) as exc:
            self._show_error(str(exc))
            self._messages = []
        self._style_static_banners()
        self._render_messages()

    def _start_new_conversation(self) -> None:
        self._active_conversation_id = None
        self._messages = []
        self._history_list.clearSelection()
        self._clear_error()
        self._style_static_banners()
        self._render_messages()
        self._prompt_input.setFocus()

    def _clear_conversation(self) -> None:
        if self._services is None or self._actor is None:
            return
        if not self._messages and self._active_conversation_id is None:
            self._render_messages()
            return
        if self._messages:
            reply = QMessageBox.question(
                self,
                "Clear Conversation",
                "Remove all messages from this conversation?\n\nThis action cannot be undone.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
        if self._active_conversation_id is None:
            self._messages = []
            self._render_messages()
            return
        try:
            self._services.ai.clear_conversation(
                self._actor,
                self._active_conversation_id,
                enterprise_id=self._selected_enterprise_id(),
            )
            self._messages = []
            self._clear_error()
            self._render_messages()
        except (ValueError, AuthorizationError) as exc:
            self._show_error(str(exc))

    def _apply_quick_prompt(self, scope: AiContextScope, prompt: str) -> None:
        for idx in range(self._scope_combo.count()):
            if str(self._scope_combo.itemData(idx)) == scope.value:
                self._scope_combo.setCurrentIndex(idx)
                break
        self._prompt_input.setText(prompt)
        self._prompt_input.setFocus()

    def _show_error(self, message: str) -> None:
        self._error_banner.setText(message)
        self._error_banner.show()

    def _clear_error(self) -> None:
        self._error_banner.hide()
        self._error_banner.setText("")

    def set_db_executor(self, executor: DbExecutor | None) -> None:
        """Attach optional serialized DbExecutor for non-blocking AI requests."""
        self._db_executor = executor

    def _set_loading(self, loading: bool) -> None:
        self._loading_label.setVisible(loading)
        self._send_btn.setEnabled(not loading)
        self._prompt_input.setEnabled(not loading)

    def _handle_send_error(self, exc: Exception, ent_id: str | None) -> None:
        if isinstance(exc, (CloudAiConsentRequiredError, AiProviderUnavailableError)):
            self._show_error(str(exc))
            self._reload_active_messages_safely(ent_id)
        elif isinstance(exc, AuthorizationError):
            self._show_error(f"Permission denied: {exc}")
        elif isinstance(exc, (ValueError, AiError)):
            self._show_error(str(exc))
            self._reload_active_messages_safely(ent_id)
        else:
            self._show_error("An unexpected error occurred while processing your request.")

    def _send_prompt(self) -> None:
        if self._services is None or self._actor is None:
            QMessageBox.information(
                self,
                "Sign In Required",
                "Please sign in before using the AI Assistant.",
            )
            return
        prompt = self._prompt_input.text().strip()
        if not prompt:
            self._show_error("Please enter a question before sending.")
            return

        ent_id = self._selected_enterprise_id()
        scope = self._selected_scope()
        provider_id = self._selected_provider_id()
        consent = self._consent_checkbox.isChecked()
        services = self._services
        actor = self._actor
        conv_id = self._active_conversation_id

        self._clear_error()
        self._set_loading(True)

        def _execute() -> tuple[str, list[AiMessage]]:
            conv, _user_msg, _reply = services.ai.send_message(
                actor,
                prompt,
                conversation_id=conv_id,
                enterprise_id=ent_id,
                context_scope=scope,
                provider_id=provider_id,
                external_consent_granted=consent,
            )
            msgs = services.ai.get_messages(actor, conv.id, enterprise_id=ent_id)
            return conv.id, msgs

        def _on_ok(payload: tuple[str, list[AiMessage]]) -> None:
            new_conv_id, msgs = payload
            self._set_loading(False)
            if self._selected_enterprise_id() != ent_id:
                self._refresh_conversations()
                return
            self._active_conversation_id = new_conv_id
            self._prompt_input.clear()
            self._messages = msgs
            self._refresh_conversations()
            self._render_messages()

        def _on_err(exc: Exception) -> None:
            self._set_loading(False)
            if self._selected_enterprise_id() != ent_id:
                return
            self._handle_send_error(exc, ent_id)

        executor = getattr(self, "_db_executor", None)
        if executor is not None:
            handle = executor.submit(
                "ai_send_message",
                _execute,
                on_success=_on_ok,
                on_error=_on_err,
            )
            if handle is not None:
                return
            self._set_loading(False)
            return

        try:
            _on_ok(_execute())
        except Exception as exc:
            _on_err(exc)

    def _reload_active_messages_safely(self, enterprise_id: str | None) -> None:
        if self._services is None or self._actor is None:
            return
        if self._active_conversation_id is None:
            convs = self._services.ai.list_conversations(
                self._actor,
                enterprise_id=enterprise_id,
                filter_by_enterprise=True,
                limit=1,
            )
            if convs:
                self._active_conversation_id = convs[0].id
        if self._active_conversation_id is not None:
            try:
                self._messages = self._services.ai.get_messages(
                    self._actor,
                    self._active_conversation_id,
                    enterprise_id=enterprise_id,
                )
            except (ValueError, AuthorizationError):
                return
            self._refresh_conversations()
            self._render_messages()

    def _render_messages(self) -> None:
        p = self._palette
        if not self._messages:
            self._chat_view.setHtml(
                f"""
                <div style="font-family: {TYPOGRAPHY.family}; padding: 20px; color: {p.text_secondary.hex()};">
                    <h2 style="margin-top: 0; margin-bottom: 6px; color: {p.primary.hex()}; font-size: 18px;">
                        Ready to assist offline
                    </h2>
                    <p style="margin-top: 0; margin-bottom: 14px; font-size: 13px;">
                        Select a context scope and enterprise above to inspect authorized financial
                        records, cash-flow forecasts, risk scores, or offline GramCred documentation.
                    </p>
                    <table cellpadding="10" cellspacing="6" width="100%">
                        <tr>
                            <td style="background-color: {p.success_subtle.hex()}; border-left: 3px solid {p.success.hex()};">
                                <b style="color: {p.success.hex()};">Facts &amp; Calculations</b><br/>
                                <span style="font-size: 12px; color: {p.text_primary.hex()};">
                                    Offline Grounded Explainer reads live authorized database records.
                                    No figures are fabricated.
                                </span>
                            </td>
                            <td style="background-color: {p.warning_subtle.hex()}; border-left: 3px solid {p.warning.hex()};">
                                <b style="color: {p.warning.hex()};">Advisory Only</b><br/>
                                <span style="font-size: 12px; color: {p.text_primary.hex()};">
                                    All interpretations are decision support only and require human review.
                                </span>
                            </td>
                        </tr>
                        <tr>
                            <td colspan="2" style="background-color: {p.surface_sunken.hex()}; border-left: 3px solid {p.border.hex()};">
                                <b style="color: {p.text_primary.hex()};">Model Availability &amp; Privacy</b><br/>
                                <span style="font-size: 12px; color: {p.text_secondary.hex()};">
                                    Generative local LLM runtimes remain honestly marked unavailable until configured.
                                    External cloud providers are blocked without explicit consent.
                                </span>
                            </td>
                        </tr>
                    </table>
                </div>
                """
            )
            return

        blocks: list[str] = [
            f"<div style='font-family: {TYPOGRAPHY.family}; font-size: {TYPOGRAPHY.size_base}px; color: {p.text_primary.hex()};'>"
        ]
        # Use single-cell HTML tables per bubble so Qt's RichText engine paints
        # solid backgrounds and uniform padding cleanly in Light and Dark modes.
        for msg in self._messages:
            ts = html.escape(format_datetime_human(msg.created_at))
            if msg.role == AiMessageRole.USER:
                blocks.append(
                    "<table width='100%' cellspacing='0' cellpadding='0' style='margin: 6px 0;'>"
                    "<tr><td width='48'></td>"
                    f"<td style='background-color: {p.primary_subtle.hex()}; "
                    f"border-left: 3px solid {p.primary.hex()}; padding: 10px 14px;'>"
                    f"<p style='margin: 0 0 4px 0; font-size: 11px; font-weight: 600; color: {p.primary.hex()};'>"
                    f"YOU &bull; SCOPE: {html.escape(humanize_label(msg.context_scope.value)).upper()} "
                    f"&bull; {ts}</p>"
                    f"<p style='margin: 0; color: {p.text_primary.hex()}; line-height: 1.5;'>"
                    f"{html.escape(msg.content)}</p>"
                    "</td></tr></table>"
                )
            elif msg.role == AiMessageRole.ERROR:
                blocks.append(
                    "<table width='100%' cellspacing='0' cellpadding='0' style='margin: 6px 0;'>"
                    f"<tr><td style='background-color: {p.danger_subtle.hex()}; "
                    f"border-left: 3px solid {p.danger.hex()}; padding: 10px 14px;'>"
                    f"<p style='margin: 0 0 4px 0; font-size: 11px; font-weight: 600; color: {p.danger.hex()};'>"
                    f"PROVIDER ERROR ({html.escape(msg.error_code or 'error')}) &bull; "
                    f"{html.escape(msg.provider_name)} &bull; {ts}</p>"
                    f"<p style='margin: 0; color: {p.text_primary.hex()}; line-height: 1.5;'>"
                    f"{html.escape(msg.content)}</p>"
                    "</td><td width='36'></td></tr></table>"
                )
            else:
                advisory_tag = " &bull; ADVISORY ONLY" if msg.is_advisory else ""
                body_html = render_markdown_to_html(msg.content, palette=p)
                blocks.append(
                    "<table width='100%' cellspacing='0' cellpadding='0' style='margin: 6px 0;'>"
                    f"<tr><td style='background-color: {p.surface_sunken.hex()}; "
                    f"border-left: 3px solid {p.success.hex()}; padding: 12px 14px;'>"
                    f"<p style='margin: 0 0 6px 0; font-size: 11px; font-weight: 600; color: {p.success.hex()};'>"
                    f"{html.escape(msg.provider_name or 'AI Assistant').upper()} "
                    f"({html.escape(msg.model_version)}){advisory_tag} &bull; {ts}</p>"
                    f"{body_html}"
                    f"<p style='margin: 8px 0 0 0; font-size: 10px; color: {p.text_tertiary.hex()};'>"
                    f"Source scope: {html.escape(CONTEXT_SCOPE_LABELS[msg.context_scope])} "
                    f"&bull; Rule-based decision support grounded in authorized local records."
                    "</p></td><td width='28'></td></tr></table>"
                )
        blocks.append("</div>")
        self._chat_view.setHtml("\n".join(blocks))
        sb = self._chat_view.verticalScrollBar()
        sb.setValue(0 if len(self._messages) <= 2 else sb.maximum())
