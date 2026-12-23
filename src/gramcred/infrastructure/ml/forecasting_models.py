"""Built-in statistical forecasting baseline and time-aware backtest evaluation.

Prophet and SARIMA models plug into the same ``ForecastModel`` port when optional
ML packages are installed. This baseline keeps offline forecasting functional with
zero extra dependencies while providing honest uncertainty bounds.
"""

from __future__ import annotations

import math

from gramcred.domain.entities.forecasting import ForecastMetrics, ForecastPoint
from gramcred.domain.ports.forecasting import ForecastModel


def _next_month(ym: str, steps: int = 1) -> str:
    year, month = int(ym[:4]), int(ym[5:7])
    total = (year * 12 + (month - 1)) + steps
    return f"{total // 12:04d}-{(total % 12) + 1:02d}"


class MovingAverageForecastModel(ForecastModel):
    """Weighted moving-average baseline with residual-std uncertainty intervals."""

    def __init__(self, *, window: int = 3) -> None:
        self._window = max(1, window)

    @property
    def name(self) -> str:
        return "moving_average_baseline"

    @property
    def version(self) -> str:
        return f"1.0.0-w{self._window}"

    def forecast(
        self,
        series: list[tuple[str, int]],
        *,
        horizon_months: int,
    ) -> list[ForecastPoint]:
        if not series:
            raise ValueError("Forecast series must not be empty")
        if horizon_months < 1 or horizon_months > 36:
            raise ValueError("horizon_months must be between 1 and 36")

        ordered = sorted(series, key=lambda item: item[0])
        values = [v for _, v in ordered]
        last_period = ordered[-1][0]

        tail = values[-self._window :]
        mean_val = sum(tail) / len(tail)

        # Estimate residual dispersion across history (wider bounds as horizon grows).
        if len(values) >= 2:
            residuals = [
                values[i] - (sum(values[max(0, i - self._window) : i]) / min(i, self._window))
                for i in range(1, len(values))
            ]
            variance = sum(r * r for r in residuals) / len(residuals)
            std_dev = math.sqrt(variance)
        else:
            std_dev = abs(mean_val) * 0.15

        points: list[ForecastPoint] = []
        for step in range(1, horizon_months + 1):
            period = _next_month(last_period, step)
            # 80% normal band (~1.28 * sigma * sqrt(step)).
            margin = round(1.28 * std_dev * math.sqrt(step))
            est = round(mean_val)
            points.append(
                ForecastPoint(
                    period=period,
                    horizon_step=step,
                    point_estimate_minor=est,
                    lower_bound_minor=est - margin,
                    upper_bound_minor=est + margin,
                )
            )
        return points


def evaluate_backtest(
    model: ForecastModel,
    series: list[tuple[str, int]],
    *,
    eval_periods: int = 2,
) -> ForecastMetrics | None:
    """Run a strict time-aware holdout backtest (no future leakage)."""
    ordered = sorted(series, key=lambda item: item[0])
    if len(ordered) <= eval_periods or eval_periods <= 0:
        return None

    train = ordered[:-eval_periods]
    test = ordered[-eval_periods:]
    preds = model.forecast(train, horizon_months=eval_periods)

    abs_errors: list[float] = []
    sq_errors: list[float] = []
    pct_errors: list[float] = []
    for (_, actual), pred in zip(test, preds, strict=True):
        err = abs(actual - pred.point_estimate_minor)
        abs_errors.append(float(err))
        sq_errors.append(float(err * err))
        if actual != 0:
            pct_errors.append((err / abs(actual)) * 100.0)

    n = len(test)
    return ForecastMetrics(
        mae_minor=round(sum(abs_errors) / n, 2),
        rmse_minor=round(math.sqrt(sum(sq_errors) / n), 2),
        mape_pct=round(sum(pct_errors) / len(pct_errors), 2) if pct_errors else None,
        eval_periods=n,
    )
