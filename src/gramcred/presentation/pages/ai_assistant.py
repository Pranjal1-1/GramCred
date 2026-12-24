"""AI Assistant page with modular provider status, context selection, and history.

Displays honest offline/model-unavailable indicators, explicit consent gate for
future cloud AI providers, advisory disclaimers on every assistant response,
RBAC denial feedback, and enterprise-isolated conversation history.
"""

from __future__ import annotations

import html
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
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
    from gramcred.presentation.services import AppServices


class AiAssistantPage(QWidget):
    """Advisory AI Assistant workspace grounded in authorized GramCred data."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._services: AppServices | None = None
        self._actor: AuthenticatedContext | None = None
        self._conversations: list[AiConversation] = []
        self._active_conversation_id: str | None = None
        self._messages: list[AiMessage] = []
        self._palette: ColorPalette = LIGHT_PALETTE
        self._setup_ui()

    def apply_theme(self, palette: ColorPalette) -> None:
        """Re-apply theme-reactive banner colors and message bubble HTML."""
        self._palette = palette
        self._style_static_banners()
        self._update_provider_banner()
        self._render_messages()

    def _style_static_banners(self) -> None:
        p = self._palette
        self._status_banner.setStyleSheet(
            f"QFrame#AiStatusBanner {{ border: 1px solid {p.border_subtle.hex()}; "
            f"border-radius: {RADII.lg}px; padding: 8px; "
            f"background-color: {p.surface.hex()}; }}"
        )
        self._model_note.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; color: {p.warning.hex()}; "
            f"font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        self._provider_desc.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; color: {p.text_secondary.hex()};"
        )
        self._error_banner.setStyleSheet(
            f"color: {p.danger.hex()}; background-color: {p.danger_subtle.hex()}; "
            f"border: 1px solid {p.danger.with_alpha(90).css_rgba()}; "
            f"border-radius: {RADII.md}px; padding: 6px 10px; font-size: {TYPOGRAPHY.size_sm}px;"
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
            subtitle="Modular advisory assistant grounded in authorized GramCred records and offline guides",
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
        banner_layout.setContentsMargins(SPACING.sm, SPACING.xs, SPACING.sm, SPACING.xs)
        banner_layout.setSpacing(SPACING.xxs)

        banner_top = QHBoxLayout()
        self._provider_badge = QLabel("Provider: Sign in required")
        self._provider_badge.setObjectName("AiProviderStatusLabel")
        self._provider_badge.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_sm}px; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        banner_top.addWidget(self._provider_badge)
        banner_top.addStretch()

        self._model_note = QLabel("Advisory Only — Human Review Required")
        self._model_note.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; color: #c48e16; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        banner_top.addWidget(self._model_note)
        banner_layout.addLayout(banner_top)

        self._provider_desc = QLabel(ADVISORY_DISCLAIMER)
        self._provider_desc.setWordWrap(True)
        self._provider_desc.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_xs}px; color: #58606c;"
        )
        banner_layout.addWidget(self._provider_desc)
        layout.addWidget(self._status_banner)

        # Controls bar: Provider | Context Scope | Enterprise | Consent Checkbox
        controls_row = QHBoxLayout()
        controls_row.setSpacing(SPACING.sm)

        controls_row.addWidget(QLabel("Provider:"))
        self._provider_combo = QComboBox()
        self._provider_combo.setObjectName("AiProviderCombo")
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        controls_row.addWidget(self._provider_combo, 2)

        controls_row.addWidget(QLabel("Context:"))
        self._scope_combo = QComboBox()
        self._scope_combo.setObjectName("AiScopeCombo")
        for scope in AiContextScope:
            # Store plain string value explicitly; PySide6 marshals StrEnum as str.
            self._scope_combo.addItem(CONTEXT_SCOPE_LABELS[scope], scope.value)
        controls_row.addWidget(self._scope_combo, 1)

        controls_row.addWidget(QLabel("Enterprise:"))
        self._enterprise_combo = QComboBox()
        self._enterprise_combo.setObjectName("AiEnterpriseCombo")
        self._enterprise_combo.addItem("All / General (No Enterprise)", "")
        self._enterprise_combo.currentIndexChanged.connect(self._on_enterprise_changed)
        controls_row.addWidget(self._enterprise_combo, 2)
        layout.addLayout(controls_row)

        self._consent_checkbox = QCheckBox(
            "I explicitly consent to sending authorized context to the selected external cloud AI provider"
        )
        self._consent_checkbox.setObjectName("AiExternalConsentCheckbox")
        self._consent_checkbox.setChecked(False)
        self._consent_checkbox.hide()
        layout.addWidget(self._consent_checkbox)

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

        history_panel = QFrame()
        hist_layout = QVBoxLayout(history_panel)
        hist_layout.setContentsMargins(0, 0, SPACING.xs, 0)
        hist_layout.setSpacing(SPACING.xs)
        hist_title = QLabel("Conversation History")
        hist_title.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_sm}px; font-weight: {TYPOGRAPHY.weight_semibold};"
        )
        hist_layout.addWidget(hist_title)
        self._history_list = QListWidget()
        self._history_list.setObjectName("AiHistoryList")
        self._history_list.setMinimumWidth(200)
        self._history_list.currentRowChanged.connect(self._on_conversation_selected)
        hist_layout.addWidget(self._history_list, 1)
        splitter.addWidget(history_panel)

        chat_panel = QFrame()
        chat_layout = QVBoxLayout(chat_panel)
        chat_layout.setContentsMargins(SPACING.xs, 0, 0, 0)
        chat_layout.setSpacing(SPACING.sm)

        self._chat_view = QTextBrowser()
        self._chat_view.setObjectName("AiChatView")
        self._chat_view.setReadOnly(True)
        self._chat_view.setOpenExternalLinks(False)
        chat_layout.addWidget(self._chat_view, 1)

        # Quick prompt shortcuts
        quick_row = QHBoxLayout()
        quick_row.setSpacing(SPACING.xs)
        for label, scope, prompt in (
            ("Explain Financials", AiContextScope.FINANCIAL_SUMMARY, "Explain the financial summary and cash flow."),
            ("Explain Forecast", AiContextScope.FORECAST, "Explain the latest cash-flow forecast and accuracy metrics."),
            ("Explain Risk", AiContextScope.RISK, "Explain the latest risk score, factors, and recommendations."),
            ("Help: Backups", AiContextScope.GENERAL, "How do encrypted backups and recovery keys work?"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("ChipButton")
            btn.clicked.connect(
                lambda checked=False, s=scope, p=prompt: self._apply_quick_prompt(s, p)
            )
            quick_row.addWidget(btn)
        quick_row.addStretch()
        chat_layout.addLayout(quick_row)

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
        self._send_btn.clicked.connect(self._send_prompt)
        composer.addWidget(self._send_btn)
        chat_layout.addLayout(composer)

        splitter.addWidget(chat_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 4)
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
        try:
            enterprises = self._services.enterprises.list_enterprises(self._actor, limit=500)
        except AuthorizationError:
            enterprises = []
        selected_idx = 0
        for idx, ent in enumerate(enterprises, start=1):
            self._enterprise_combo.addItem(f"{ent.code} — {ent.name}", ent.id)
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

        self._provider_badge.setText(f"{info.display_name} — [{tag}]")
        self._provider_badge.setStyleSheet(
            f"font-size: {TYPOGRAPHY.size_sm}px; font-weight: {TYPOGRAPHY.weight_semibold}; "
            f"color: {color};"
        )
        self._provider_desc.setText(f"{info.description}  {ADVISORY_DISCLAIMER}")
        self._consent_checkbox.setVisible(info.requires_consent)

    def _refresh_conversations(self) -> None:
        if self._services is None or self._actor is None:
            return
        ent_id = self._selected_enterprise_id()
        self._conversations = self._services.ai.list_conversations(
            self._actor,
            enterprise_id=ent_id,
            filter_by_enterprise=True,
            limit=50,
        )
        self._history_list.blockSignals(True)
        self._history_list.clear()
        selected_row = -1
        for idx, conv in enumerate(self._conversations):
            item = QListWidgetItem(conv.title)
            item.setToolTip(f"Scope: {conv.context_scope.value}\nUpdated: {conv.updated_at}")
            item.setData(Qt.ItemDataRole.UserRole, conv.id)
            self._history_list.addItem(item)
            if conv.id == self._active_conversation_id:
                selected_row = idx
        if selected_row >= 0:
            self._history_list.setCurrentRow(selected_row)
        self._history_list.blockSignals(False)

    def _on_conversation_selected(self, row: int) -> None:
        if self._services is None or self._actor is None:
            return
        if not (0 <= row < len(self._conversations)):
            return
        conv = self._conversations[row]
        self._active_conversation_id = conv.id
        self._clear_error()
        try:
            self._messages = self._services.ai.get_messages(
                self._actor,
                conv.id,
                enterprise_id=self._selected_enterprise_id(),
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

    def _set_loading(self, loading: bool) -> None:
        self._loading_label.setVisible(loading)
        self._send_btn.setEnabled(not loading)
        self._prompt_input.setEnabled(not loading)
        QApplication.processEvents()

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

        self._clear_error()
        self._set_loading(True)
        try:
            conv, _user_msg, _reply = self._services.ai.send_message(
                self._actor,
                prompt,
                conversation_id=self._active_conversation_id,
                enterprise_id=ent_id,
                context_scope=scope,
                provider_id=provider_id,
                external_consent_granted=consent,
            )
            self._active_conversation_id = conv.id
            self._prompt_input.clear()
            self._messages = self._services.ai.get_messages(
                self._actor,
                conv.id,
                enterprise_id=ent_id,
            )
            self._refresh_conversations()
            self._render_messages()
        except CloudAiConsentRequiredError as exc:
            self._show_error(str(exc))
            self._reload_active_messages_safely(ent_id)
        except AiProviderUnavailableError as exc:
            self._show_error(str(exc))
            self._reload_active_messages_safely(ent_id)
        except AuthorizationError as exc:
            self._show_error(f"Permission denied: {exc}")
        except (ValueError, AiError) as exc:
            self._show_error(str(exc))
            self._reload_active_messages_safely(ent_id)
        finally:
            self._set_loading(False)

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
                <div style="font-family: {TYPOGRAPHY.family}; padding: 18px; color: {p.text_secondary.hex()};">
                    <h3 style="margin-top: 0; color: {p.primary.hex()};">Ready to assist offline</h3>
                    <p>Ask a question about an enterprise's financial summary, cash-flow forecast,
                    risk assessment, report snapshot, or GramCred usage.</p>
                    <ul>
                        <li><b>Offline Grounded Explainer</b> works 100% locally using real,
                        authorized GramCred data — never fabricated figures.</li>
                        <li><b>Generative LLM providers</b> remain clearly marked unavailable or
                        require explicit consent before any external data leaves this device.</li>
                        <li>All recommendations are <b>advisory only</b> and require human review.</li>
                    </ul>
                </div>
                """
            )
            return

        blocks: list[str] = [
            f"<div style='font-family: {TYPOGRAPHY.family}; font-size: {TYPOGRAPHY.size_base}px; color: {p.text_primary.hex()};'>"
        ]
        for msg in self._messages:
            if msg.role == AiMessageRole.USER:
                blocks.append(
                    f"<div style='margin: 8px 0; padding: 10px 12px; border-radius: 6px; "
                    f"background: {p.primary_subtle.hex()}; border-left: 3px solid {p.primary.hex()};'>"
                    f"<div style='font-size: 11px; font-weight: 600; color: {p.primary.hex()};'>"
                    f"You &bull; scope: {html.escape(msg.context_scope.value)}</div>"
                    f"<div style='margin-top: 4px; color: {p.text_primary.hex()};'>{html.escape(msg.content)}</div>"
                    "</div>"
                )
            elif msg.role == AiMessageRole.ERROR:
                blocks.append(
                    f"<div style='margin: 8px 0; padding: 10px 12px; border-radius: 6px; "
                    f"background: {p.danger_subtle.hex()}; border-left: 3px solid {p.danger.hex()};'>"
                    f"<div style='font-size: 11px; font-weight: 600; color: {p.danger.hex()};'>"
                    f"Error ({html.escape(msg.error_code or 'error')}) &bull; "
                    f"{html.escape(msg.provider_name)}</div>"
                    f"<div style='margin-top: 4px; color: {p.text_primary.hex()};'>{html.escape(msg.content)}</div>"
                    "</div>"
                )
            else:
                advisory_tag = " &bull; ADVISORY ONLY" if msg.is_advisory else ""
                body_html = render_markdown_to_html(msg.content)
                blocks.append(
                    f"<div style='margin: 8px 0; padding: 10px 12px; border-radius: 6px; "
                    f"background: {p.success_subtle.hex()}; border-left: 3px solid {p.success.hex()};'>"
                    f"<div style='font-size: 11px; font-weight: 600; color: {p.success.hex()};'>"
                    f"{html.escape(msg.provider_name or 'AI Assistant')} "
                    f"({html.escape(msg.model_version)}){advisory_tag}</div>"
                    f"<div style='margin-top: 4px; color: {p.text_primary.hex()};'>{body_html}</div>"
                    "</div>"
                )
        blocks.append("</div>")
        self._chat_view.setHtml("\n".join(blocks))
        sb = self._chat_view.verticalScrollBar()
        sb.setValue(sb.maximum())
