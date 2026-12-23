"""Concrete AI provider adapters for GramCred.

Design rules:
- Zero fabricated figures: rule-based explanations format exact values from
  ``AiContextBundle.facts`` only.
- Honest status reporting: unconfigured local LLM runtimes and cloud providers
  explicitly report ``UNAVAILABLE`` / ``REQUIRES_CONSENT`` and never pretend
  to be an active generative model.
- Explicit consent gate: cloud providers raise ``CloudAiConsentRequiredError``
  before any external transmission can occur.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from gramcred.domain.entities.ai import (
    ADVISORY_DISCLAIMER,
    AiContextBundle,
    AiContextScope,
    AiMessage,
    AiProviderInfo,
    AiProviderKind,
    AiProviderStatus,
    AiProviderUnavailableError,
    AiResponse,
    CloudAiConsentRequiredError,
)
from gramcred.domain.entities.financial import minor_to_decimal
from gramcred.domain.ports.ai import AiProvider

if TYPE_CHECKING:
    from collections.abc import Sequence


def _fmt_money(minor_value: Any, currency: str = "INR") -> str:
    """Format an exact integer minor-unit amount without float conversion."""
    try:
        dec = minor_to_decimal(int(minor_value))
    except (TypeError, ValueError):
        return f"Unavailable ({currency})"
    return f"{currency} {dec:,.2f}"


class LocalGroundedExplainerProvider(AiProvider):
    """Deterministic, 100% offline grounded explainer (NOT a generative LLM).

    Reads only authorized ``AiContextBundle.facts`` and bundled Knowledge Center
    snippets so zero numbers are fabricated and zero data leaves the device.
    """

    PROVIDER_ID = "offline_grounded_explainer"
    MODEL_VERSION = "deterministic-1.0"

    def info(self) -> AiProviderInfo:
        return AiProviderInfo(
            provider_id=self.PROVIDER_ID,
            display_name="Offline Grounded Explainer (Rule-Based)",
            kind=AiProviderKind.LOCAL_RULE_BASED,
            status=AiProviderStatus.AVAILABLE,
            model_version=self.MODEL_VERSION,
            is_offline=True,
            requires_consent=False,
            description=(
                "100% offline deterministic explainer grounded in authorized GramCred "
                "records and Knowledge Center articles. This is NOT a generative LLM."
            ),
        )

    def generate(
        self,
        prompt: str,
        context: AiContextBundle,
        history: Sequence[AiMessage],
        *,
        external_consent_granted: bool = False,
    ) -> AiResponse:
        del external_consent_granted  # Local provider never sends data externally.
        info = self.info()
        clean_prompt = prompt.strip()
        citations: list[str] = []

        if context.scope == AiContextScope.FINANCIAL_SUMMARY:
            body, scope_citations = self._explain_financials(context, clean_prompt)
            citations.extend(scope_citations)
        elif context.scope == AiContextScope.FORECAST:
            body, scope_citations = self._explain_forecast(context)
            citations.extend(scope_citations)
        elif context.scope == AiContextScope.RISK:
            body, scope_citations = self._explain_risk(context)
            citations.extend(scope_citations)
        elif context.scope == AiContextScope.REPORT:
            body, scope_citations = self._explain_report(context)
            citations.extend(scope_citations)
        elif context.scope == AiContextScope.ENTERPRISE:
            body, scope_citations = self._explain_enterprise(context)
            citations.extend(scope_citations)
        else:
            body, scope_citations = self._answer_general(context, clean_prompt, len(history))
            citations.extend(scope_citations)

        if context.warnings:
            warning_lines = "\n".join(f"- {w}" for w in context.warnings)
            body = f"{body}\n\n**Data / Context Notes**\n{warning_lines}"

        body = (
            f"{body}\n\n"
            "_Mode: Offline Grounded Explainer (rule-based, not a generative LLM). "
            "All figures come directly from authorized GramCred records._"
        )

        return AiResponse(
            content=body,
            provider_id=info.provider_id,
            provider_name=info.display_name,
            model_version=info.model_version,
            kind=info.kind,
            used_context_scope=context.scope,
            is_advisory=True,
            disclaimer=ADVISORY_DISCLAIMER,
            citations=tuple(citations),
        )

    def _explain_financials(
        self,
        context: AiContextBundle,
        prompt: str,
    ) -> tuple[str, list[str]]:
        facts = context.facts
        if not facts.get("has_enterprise"):
            return (
                "Please select an enterprise before requesting a financial summary explanation. "
                "No financial figures were accessed or fabricated.",
                [],
            )
        currency = str(facts.get("currency", "INR"))
        ent_label = context.enterprise_name or str(context.enterprise_id or "Selected Enterprise")
        tx_count = int(facts.get("transaction_count", 0))
        if tx_count == 0:
            return (
                f"**Financial Summary — {ent_label}**\n\n"
                f"No effective transactions are recorded for **{ent_label}** ({currency}). "
                "Record income or expense entries in **Financials** (or import a validated CSV) "
                "to enable grounded cash-flow analysis.",
                [f"enterprise:{context.enterprise_id}"],
            )

        income = _fmt_money(facts.get("total_income_minor", 0), currency)
        expense = _fmt_money(facts.get("total_expense_minor", 0), currency)
        net = int(facts.get("net_cash_flow_minor", 0))
        net_str = _fmt_money(net, currency)
        receivable = _fmt_money(facts.get("total_receivable_minor", 0), currency)
        payable = _fmt_money(facts.get("total_payable_minor", 0), currency)
        outstanding_loan = _fmt_money(facts.get("outstanding_loan_minor", 0), currency)

        if net > 0:
            position = "positive net cash flow (recorded income exceeds expenses)."
        elif net < 0:
            position = "negative net cash flow (recorded expenses exceed income)."
        else:
            position = "break-even net cash flow (recorded income equals expenses)."

        lines = [
            f"**Financial Summary Explanation — {ent_label}**",
            "",
            f"Based on **{tx_count}** effective ledger transaction(s) in `{currency}`:",
            f"- **Total Income**: {income}",
            f"- **Total Expense**: {expense}",
            f"- **Net Cash Flow**: {net_str} — {position}",
            f"- **Receivables**: {receivable}",
            f"- **Payables**: {payable}",
            f"- **Outstanding Loan Principal**: {outstanding_loan}",
        ]
        inc_minor = int(facts.get("total_income_minor", 0))
        exp_minor = int(facts.get("total_expense_minor", 0))
        if inc_minor > 0:
            ratio_pct = (exp_minor / inc_minor) * 100.0
            lines.append(f"- **Expense-to-Income Ratio**: {ratio_pct:.1f}%")

        q_lower = prompt.lower()
        if "loan" in q_lower or "debt" in q_lower:
            disbursed = _fmt_money(facts.get("total_loan_disbursed_minor", 0), currency)
            repaid = _fmt_money(facts.get("total_repayment_minor", 0), currency)
            lines.extend(
                [
                    "",
                    "**Loan Detail**",
                    f"- Total Disbursed: {disbursed}",
                    f"- Total Repaid: {repaid}",
                    f"- Outstanding Principal: {outstanding_loan}",
                ]
            )

        lines.extend(
            [
                "",
                "_Note: Reversed original entries and reversal rows are excluded from "
                "effective summary totals._",
            ]
        )
        return "\n".join(lines), [f"enterprise:{context.enterprise_id}", "ledger:effective_summary"]

    def _explain_forecast(self, context: AiContextBundle) -> tuple[str, list[str]]:
        facts = context.facts
        if not facts.get("has_enterprise"):
            return (
                "Please select an enterprise to inspect and explain its cash-flow forecast.",
                [],
            )
        ent_label = context.enterprise_name or str(context.enterprise_id or "Selected Enterprise")
        if not facts.get("has_forecast"):
            return (
                f"**Forecast Explanation — {ent_label}**\n\n"
                "No persisted forecast run exists yet for this enterprise. "
                "Open **Forecasting**, build a feature dataset, and run the Moving Average "
                "baseline model first.",
                [f"enterprise:{context.enterprise_id}"],
            )

        currency = str(facts.get("currency", "INR"))
        lines = [
            f"**Forecast Explanation — {ent_label}**",
            "",
            f"- **Model**: {facts['model_name']} (`{facts['model_version']}`)",
            f"- **Horizon**: {facts['horizon_months']} month(s)",
            f"- **Dataset SHA-256**: `{str(facts['dataset_sha256'])[:16]}...`",
            f"- **Created (UTC)**: {facts['created_at']}",
        ]
        if facts.get("data_quality_note"):
            lines.append(f"- **Data Quality Note**: {facts['data_quality_note']}")

        metrics = facts.get("metrics")
        if isinstance(metrics, dict):
            mae = _fmt_money(metrics.get("mae_minor", 0), currency)
            rmse = _fmt_money(metrics.get("rmse_minor", 0), currency)
            mape = metrics.get("mape_pct")
            mape_str = f"{float(mape):.1f}%" if mape is not None else "N/A"
            lines.extend(
                [
                    "",
                    f"**Holdout Backtest Metrics ({metrics.get('eval_periods', 0)} period(s))**",
                    f"- MAE: {mae}",
                    f"- RMSE: {rmse}",
                    f"- MAPE: {mape_str}",
                ]
            )

        points = facts.get("points", [])
        if points:
            lines.extend(["", "**Projected Periods**"])
            for pt in points:
                est = _fmt_money(pt["point_estimate_minor"], currency)
                lo = _fmt_money(pt["lower_bound_minor"], currency)
                hi = _fmt_money(pt["upper_bound_minor"], currency)
                lines.append(f"- `{pt['period']}`: **{est}** (range: {lo} to {hi})")

        return "\n".join(lines), [
            f"forecast_run:{facts['run_id']}",
            f"dataset:{str(facts['dataset_sha256'])[:16]}",
        ]

    def _explain_risk(self, context: AiContextBundle) -> tuple[str, list[str]]:
        facts = context.facts
        if not facts.get("has_enterprise"):
            return (
                "Please select an enterprise to inspect and explain its risk assessment.",
                [],
            )
        ent_label = context.enterprise_name or str(context.enterprise_id or "Selected Enterprise")
        if not facts.get("has_risk"):
            return (
                f"**Risk Assessment Explanation — {ent_label}**\n\n"
                "No persisted risk assessment exists yet for this enterprise. "
                "Open **Risk** and evaluate a versioned feature dataset first.",
                [f"enterprise:{context.enterprise_id}"],
            )

        level = str(facts["level"]).upper()
        lines = [
            f"**Risk Assessment Explanation — {ent_label}**",
            "",
            f"- **Score**: {facts['score']} / 100 (**{level} RISK**)",
            f"- **Engine**: {facts['engine_name']} (`{facts['engine_version']}`)",
            f"- **Assessed (UTC)**: {facts['created_at']}",
        ]
        factors = facts.get("factors", [])
        lines.extend(["", "**Triggered Risk Factors**"])
        if factors:
            for factor in factors:
                lines.append(
                    f"- **{factor['label']}** (+{factor['points']} pts, `{factor['source']}`): "
                    f"{factor['evidence']}"
                )
        else:
            lines.append("- No deterministic risk flags were triggered on the analyzed dataset.")

        recs = facts.get("recommendations", [])
        if recs:
            lines.extend(["", "**Advisory Recommendations (Human Review Required)**"])
            for rec in recs:
                lines.append(
                    f"- {rec['reason']} — _Evidence:_ {rec['evidence']} "
                    f"(confidence: `{rec['confidence']}`, window: {rec['time_window']})."
                )

        return "\n".join(lines), [f"risk_assessment:{facts['assessment_id']}"]

    def _explain_report(self, context: AiContextBundle) -> tuple[str, list[str]]:
        facts = context.facts
        mode = facts.get("mode", "none")
        if mode == "enterprise_snapshot":
            currency = str(facts.get("currency", "INR"))
            ent_label = context.enterprise_name or str(context.enterprise_id or "Enterprise")
            lines = [
                f"**Enterprise Report Summary — {ent_label}**",
                "",
                f"- **Status**: `{facts.get('status', 'unknown')}` (v{facts.get('version', '?')})",
                f"- **Sector**: {facts.get('sector') or 'Unspecified'}",
            ]
            if facts.get("financial_included"):
                lines.extend(
                    [
                        f"- **Income**: {_fmt_money(facts.get('total_income_minor', 0), currency)}",
                        f"- **Expense**: {_fmt_money(facts.get('total_expense_minor', 0), currency)}",
                        f"- **Net Cash Flow**: {_fmt_money(facts.get('net_cash_flow_minor', 0), currency)}",
                        f"- **Outstanding Loan**: {_fmt_money(facts.get('outstanding_loan_minor', 0), currency)}",
                    ]
                )
            if facts.get("latest_risk_score") is not None:
                lines.append(
                    f"- **Latest Risk**: {facts['latest_risk_score']}/100 "
                    f"({str(facts['latest_risk_level']).upper()})"
                )
            return "\n".join(lines), [f"enterprise:{context.enterprise_id}"]

        if mode == "portfolio_report":
            currency = str(facts.get("currency", "INR"))
            lines = [
                f"**Latest Portfolio Report — {facts['title']}**",
                "",
                f"- **Type**: `{facts['report_type']}`",
                f"- **SHA-256**: `{str(facts['content_sha256'])[:16]}...`",
                f"- **Generated (UTC)**: {facts['created_at']}",
                f"- **Enterprises**: {facts.get('total_enterprises', 0)} total "
                f"({facts.get('active_enterprises', 0)} active, "
                f"{facts.get('archived_enterprises', 0)} archived)",
                f"- **Total Income**: {_fmt_money(facts.get('total_income_minor', 0), currency)}",
                f"- **Total Expense**: {_fmt_money(facts.get('total_expense_minor', 0), currency)}",
                f"- **Net Cash Flow**: {_fmt_money(facts.get('net_cash_flow_minor', 0), currency)}",
                f"- **Outstanding Loans**: {_fmt_money(facts.get('total_outstanding_loan_minor', 0), currency)}",
                f"- **Risk Distribution**: Low={facts.get('risk_low_count', 0)}, "
                f"Medium={facts.get('risk_medium_count', 0)}, "
                f"High={facts.get('risk_high_count', 0)}",
            ]
            return "\n".join(lines), [f"report:{facts['report_id']}"]

        return (
            "No persisted portfolio report was found yet. Open **Reports** and click "
            "**Generate Snapshot** to create a reproducible SHA-256 snapshot.",
            [],
        )

    def _explain_enterprise(self, context: AiContextBundle) -> tuple[str, list[str]]:
        facts = context.facts
        if not facts.get("has_enterprise"):
            total = int(facts.get("enterprise_count", 0))
            return (
                f"There are currently **{total}** enterprise record(s) visible in this workspace. "
                "Select a specific enterprise from the context selector to inspect its profile.",
                [],
            )
        lines = [
            f"**Enterprise Profile — {facts['name']} (`{facts['code']}`)**",
            "",
            f"- **Status**: `{facts['status']}` (Revision v{facts['version']})",
            f"- **Sector**: {facts.get('sector') or 'Unspecified'}",
            f"- **Location**: {facts.get('location') or 'Unspecified'}",
            f"- **Owner**: {facts.get('owner_name') or 'Unspecified'}",
            f"- **Last Updated (UTC)**: {facts['updated_at']}",
        ]
        return "\n".join(lines), [f"enterprise:{context.enterprise_id}"]

    def _answer_general(
        self,
        context: AiContextBundle,
        prompt: str,
        history_len: int,
    ) -> tuple[str, list[str]]:
        snippets = context.knowledge_snippets
        if snippets:
            lines = [
                f"Here is offline documentation relevant to your question (`{prompt}`):",
                "",
            ]
            citations: list[str] = []
            for title, summary in snippets:
                lines.append(f"- **{title}**: {summary}")
                citations.append(f"knowledge:{title}")
            lines.extend(
                [
                    "",
                    "Open the **Knowledge** page to read the full guides offline, or switch the "
                    "AI Assistant context scope (`Financial Summary`, `Forecast`, `Risk`, "
                    "`Report`) to explain authorized enterprise data.",
                ]
            )
            return "\n".join(lines), citations

        greeting = "Welcome back — " if history_len > 0 else ""
        return (
            f"{greeting}I am running in **Offline Grounded Explainer** mode (rule-based, not a "
            "generative LLM). I did not find a matching offline Knowledge Center article for "
            f"`{prompt}`.\n\n"
            "Try asking about:\n"
            "- **Financial ledger** (e.g., `How do reversals or CSV imports work?`)\n"
            "- **Forecasting** (e.g., `Explain MAE, RMSE, and Moving Average forecasts`)\n"
            "- **Risk scoring** (e.g., `How are risk bands calculated?`)\n"
            "- **Backups & encryption** (e.g., `How do Recovery Keys and DPAPI work?`)\n"
            "- Or select an **Enterprise** and switch context scope to analyze live data.",
            [],
        )


class UnconfiguredLocalModelProvider(AiProvider):
    """Placeholder slot for a future local generative LLM runtime (e.g., Ollama)."""

    PROVIDER_ID = "local_llm_unconfigured"

    def info(self) -> AiProviderInfo:
        return AiProviderInfo(
            provider_id=self.PROVIDER_ID,
            display_name="Local Generative LLM (Not Configured)",
            kind=AiProviderKind.LOCAL_MODEL,
            status=AiProviderStatus.UNAVAILABLE,
            model_version="none",
            is_offline=True,
            requires_consent=False,
            description=(
                "Modular slot for a local LLM runtime (e.g., Ollama or llama.cpp). "
                "No local model runtime is installed or configured in this build."
            ),
        )

    def generate(
        self,
        prompt: str,
        context: AiContextBundle,
        history: Sequence[AiMessage],
        *,
        external_consent_granted: bool = False,
    ) -> AiResponse:
        del prompt, context, history, external_consent_granted
        raise AiProviderUnavailableError(
            "No local generative LLM runtime is configured. Switch to "
            "'Offline Grounded Explainer (Rule-Based)' for offline analysis grounded "
            "in GramCred records."
        )


class CloudAiProviderStub(AiProvider):
    """Future external cloud AI provider slot with mandatory user consent gate."""

    PROVIDER_ID = "cloud_api_future"

    def info(self) -> AiProviderInfo:
        return AiProviderInfo(
            provider_id=self.PROVIDER_ID,
            display_name="Cloud AI Provider (Consent Required / Not Configured)",
            kind=AiProviderKind.CLOUD_API,
            status=AiProviderStatus.REQUIRES_CONSENT,
            model_version="none",
            is_offline=False,
            requires_consent=True,
            description=(
                "Future external cloud LLM slot. Financial data is NEVER transmitted "
                "without explicit user consent. No cloud API endpoint or key is configured."
            ),
        )

    def generate(
        self,
        prompt: str,
        context: AiContextBundle,
        history: Sequence[AiMessage],
        *,
        external_consent_granted: bool = False,
    ) -> AiResponse:
        del prompt, context, history
        if not external_consent_granted:
            raise CloudAiConsentRequiredError(
                "External AI consent required: GramCred will never send financial or "
                "enterprise data to a cloud AI provider without your explicit approval."
            )
        raise AiProviderUnavailableError(
            "No external cloud AI endpoint or API key is configured in this build. "
            "GramCred remains offline-first; no data was transmitted."
        )


class AiProviderRegistry:
    """In-memory registry of pluggable ``AiProvider`` instances."""

    def __init__(self, providers: Sequence[AiProvider], *, default_id: str) -> None:
        self._providers: dict[str, AiProvider] = {}
        for provider in providers:
            self._providers[provider.info().provider_id] = provider
        if default_id not in self._providers:
            raise ValueError(f"Default AI provider not registered: {default_id}")
        self._default_id = default_id

    @property
    def default_provider_id(self) -> str:
        return self._default_id

    def list_infos(self) -> list[AiProviderInfo]:
        return [p.info() for p in self._providers.values()]

    def get(self, provider_id: str | None = None) -> AiProvider:
        target = provider_id or self._default_id
        provider = self._providers.get(target)
        if provider is None:
            raise AiProviderUnavailableError(f"Unknown AI provider: {target}")
        return provider


def build_default_provider_registry() -> AiProviderRegistry:
    """Create the default V1 AI provider registry (offline-first and honest)."""
    return AiProviderRegistry(
        providers=[
            LocalGroundedExplainerProvider(),
            UnconfiguredLocalModelProvider(),
            CloudAiProviderStub(),
        ],
        default_id=LocalGroundedExplainerProvider.PROVIDER_ID,
    )


__all__ = [
    "AiProviderRegistry",
    "CloudAiProviderStub",
    "LocalGroundedExplainerProvider",
    "UnconfiguredLocalModelProvider",
    "build_default_provider_registry",
]
