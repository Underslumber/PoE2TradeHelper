"""Small, conservative weekly market forecast helpers."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any


_MIN_BACKTESTS_FOR_MOMENTUM = 6
_MOMENTUM_MAE_RATIO = 0.8
_MAX_DISPLAY_WEEKS = 8


def _valid_daily(daily: dict[date, float]) -> dict[date, float]:
    points: dict[date, float] = {}
    for raw_day, raw_value in daily.items():
        if isinstance(raw_day, datetime):
            day = raw_day.date()
        elif isinstance(raw_day, date):
            day = raw_day
        else:
            continue
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            points[day] = value
    return points


def _pct_change(start: float, end: float) -> float:
    return (end / start - 1.0) * 100.0


def _weekly_returns(points: dict[date, float], as_of: date) -> list[dict[str, Any]]:
    """Return the exact seven-day periods ending on the as-of weekly cadence."""
    result: list[dict[str, Any]] = []
    end_day = as_of
    while end_day in points and end_day - timedelta(days=7) in points:
        start_day = end_day - timedelta(days=7)
        result.append({
            "date": end_day.isoformat(),
            "change_pct": _pct_change(points[start_day], points[end_day]),
        })
        end_day = start_day
    return result


def _completed_week_residuals(points: dict[date, float]) -> list[list[float]]:
    weeks: list[list[float]] = []
    if points:
        first = min(points)
        last = max(points)
        monday = first - timedelta(days=first.weekday())
        while monday + timedelta(days=6) <= last:
            week_days = [monday + timedelta(days=offset) for offset in range(7)]
            prior_sunday = monday - timedelta(days=1)
            # A complete Monday-Sunday week needs all seven daily prices and
            # the prior Sunday, so every within-week daily return is observed.
            if prior_sunday in points and all(day in points for day in week_days):
                log_returns = [
                    math.log(points[day] / points[day - timedelta(days=1)])
                    for day in week_days
                ]
                average = sum(log_returns) / 7.0
                week_values = [0.0] * 7
                for day, log_return in zip(week_days, log_returns):
                    week_values[day.weekday()] = (math.exp(log_return - average) - 1.0) * 100.0
                weeks.append(week_values)
            monday += timedelta(days=7)
    return weeks


def _weekday_stats(weeks: list[list[float]]) -> list[dict[str, Any]]:
    residuals = {weekday: [week[weekday] for week in weeks] for weekday in range(7)}
    return [
        {
            "weekday": weekday,
            "median_pct": median(values) if values else None,
            "count": len(values),
        }
        for weekday, values in residuals.items()
    ]


def _weekday_validation(weeks: list[list[float]]) -> dict[str, Any] | None:
    if len(weeks) < 12:
        return None
    midpoint = len(weeks) // 2
    train_weeks = weeks[:midpoint]
    test_weeks = weeks[midpoint:]
    train_medians = [median(week[weekday] for week in train_weeks) for weekday in range(7)]
    # Choose the highest signed median, favoring positive performance; if all
    # days are negative this picks the least negative one. Ties use weekday.
    weekday = max(range(7), key=lambda item: (train_medians[item], -item))
    test_values = [week[weekday] for week in test_weeks]
    return {
        "weekday": weekday,
        "train_median_pct": train_medians[weekday],
        "test_median_pct": median(test_values),
        "test_count": len(test_values),
        "positive_count": sum(value > 0 for value in test_values),
    }


def weekly_forecast(daily: dict[date, float]) -> dict[str, Any]:
    """Summarize daily prices and produce a conservatively selected 7d forecast.

    Backtests use adjacent, non-overlapping seven-day returns. For each target
    week, the candidate momentum prediction is the preceding week's return.
    Momentum is selected only with at least six such forecasts and at least a
    20% MAE reduction versus the flat (zero-change) baseline.
    """
    points = _valid_daily(daily)
    as_of = max(points) if points else None
    weekly = _weekly_returns(points, as_of) if as_of else []
    complete_weeks = _completed_week_residuals(points)

    # Newest first for the public history; reverse only for chronological
    # walk-forward error calculations.
    display_weeks = weekly[:_MAX_DISPLAY_WEEKS]
    chronological = list(reversed(weekly))
    errors_flat: list[float] = []
    errors_momentum: list[float] = []
    strategy_errors: list[float] = []
    for index in range(1, len(chronological)):
        previous = chronological[index - 1]["change_pct"]
        actual = chronological[index]["change_pct"]
        # At this point only forecasts with earlier target weeks have
        # completed, so the strategy decision cannot see this target's result.
        prior_count = len(errors_flat)
        prior_flat = sum(errors_flat) / prior_count if prior_count else None
        prior_momentum = sum(errors_momentum) / prior_count if prior_count else None
        choose_momentum = (
            prior_count >= _MIN_BACKTESTS_FOR_MOMENTUM
            and prior_flat is not None
            and prior_momentum is not None
            and prior_flat > 0
            and prior_momentum <= prior_flat * _MOMENTUM_MAE_RATIO
        )
        if prior_count >= _MIN_BACKTESTS_FOR_MOMENTUM:
            prediction = previous if choose_momentum else 0.0
            strategy_errors.append(abs(actual - prediction))
        errors_flat.append(abs(actual))
        errors_momentum.append(abs(actual - previous))

    backtest_count = len(errors_flat)
    baseline_error = sum(errors_flat) / backtest_count if backtest_count else None
    model_error = sum(errors_momentum) / backtest_count if backtest_count else None
    strategy_error = sum(strategy_errors) / len(strategy_errors) if strategy_errors else None
    has_edge = (
        backtest_count >= _MIN_BACKTESTS_FOR_MOMENTUM
        and baseline_error is not None
        and model_error is not None
        and baseline_error > 0
        and model_error <= baseline_error * _MOMENTUM_MAE_RATIO
    )
    model = "momentum" if has_edge else "flat"
    latest_change = weekly[0]["change_pct"] if weekly else None
    forecast = latest_change if model == "momentum" else 0.0
    if not weekly:
        forecast = None

    if not weekly:
        status = "insufficient_data"
        confidence = "low"
    else:
        status = "ok" if backtest_count >= _MIN_BACKTESTS_FOR_MOMENTUM else "insufficient_data"
        confidence = "high" if has_edge and backtest_count >= 12 else (
            "medium" if backtest_count >= _MIN_BACKTESTS_FOR_MOMENTUM else "low"
        )

    return {
        "as_of": as_of.isoformat() if as_of else None,
        "weekly_change_pct": latest_change,
        "weeks": display_weeks,
        "full_week_count": len(complete_weeks),
        "weekdays": _weekday_stats(complete_weeks),
        "weekday_validation": _weekday_validation(complete_weeks),
        "forecast_pct": forecast,
        "baseline_error_pct": baseline_error,
        "model_error_pct": model_error,
        "strategy_error_pct": strategy_error,
        "backtest_count": backtest_count,
        "strategy_test_count": len(strategy_errors),
        "model": model,
        "confidence": confidence,
        "status": status,
    }
