from datetime import date, timedelta
import math

import pytest

from app.weekly_market import weekly_forecast


def _daily_from_weekly_returns(returns: list[float], start: date | None = None):
    start = start or date(2026, 1, 5)  # Monday
    daily = {}
    for day_index in range(len(returns) * 7 + 1):
        week, day = divmod(day_index, 7)
        if week == len(returns):
            factor = 1 + returns[-1] / 100
            price = 100 * math.prod(1 + value / 100 for value in returns[:-1]) * factor
        else:
            factor = 1 + returns[week] / 100
            price = 100 * math.prod(1 + value / 100 for value in returns[:week]) * factor ** (day / 7)
        daily[start + timedelta(days=day_index)] = price
    return daily


def test_weekly_forecast_has_stable_schema_and_exact_seven_day_change():
    start = date(2026, 1, 5)
    daily = {start + timedelta(days=day): 100 + day for day in range(8)}

    result = weekly_forecast(daily)

    assert set(result) == {
        "as_of", "weekly_change_pct", "weeks", "weekdays", "forecast_pct",
        "baseline_error_pct", "model_error_pct", "strategy_error_pct",
        "full_week_count", "weekday_validation", "backtest_count", "strategy_test_count", "model",
        "confidence", "status",
    }
    assert result["as_of"] == (start + timedelta(days=7)).isoformat()
    assert result["weekly_change_pct"] == pytest.approx(7.0)
    assert result["weeks"] == [{"date": (start + timedelta(days=7)).isoformat(), "change_pct": pytest.approx(7.0)}]
    assert result["weekdays"][0] == {"weekday": 0, "median_pct": None, "count": 0}


def test_walk_forward_uses_six_nonoverlapping_windows_and_selects_material_edge():
    result = weekly_forecast(_daily_from_weekly_returns([5.0] * 7))

    assert result["backtest_count"] == 6
    assert result["baseline_error_pct"] == pytest.approx(5.0)
    assert abs(result["model_error_pct"]) < 1e-10
    assert result["model"] == "momentum"
    assert result["forecast_pct"] == pytest.approx(5.0)
    assert result["status"] == "ok"


def test_flat_model_wins_when_momentum_has_no_edge():
    result = weekly_forecast(_daily_from_weekly_returns([0.0] * 7))

    assert result["backtest_count"] == 6
    assert result["baseline_error_pct"] == 0.0
    assert result["model_error_pct"] == 0.0
    assert result["model"] == "flat"
    assert result["forecast_pct"] == 0.0


def test_strategy_error_is_prequential_after_six_completed_selection_windows():
    result = weekly_forecast(_daily_from_weekly_returns([5.0] * 14))

    assert result["backtest_count"] == 13
    assert result["strategy_test_count"] == 7
    assert result["strategy_error_pct"] == pytest.approx(0.0, abs=1e-10)


def test_weekday_stats_detrend_complete_calendar_weeks_only():
    start = date(2026, 1, 5)  # Monday
    daily = {start: 100.0}
    for day in range(1, 14):
        previous = daily[start + timedelta(days=day - 1)]
        daily[start + timedelta(days=day)] = previous * (1.1 if (start + timedelta(days=day)).weekday() == 0 else 1.0)

    result = weekly_forecast(daily)
    weekdays = result["weekdays"]

    assert len(weekdays) == 7
    assert [item["weekday"] for item in weekdays] == list(range(7))
    assert all(item["count"] == 1 for item in weekdays)
    assert weekdays[0]["median_pct"] > 0
    assert all(item["median_pct"] < 0 for item in weekdays[1:])
    assert result["weekday_validation"] is None


def test_weekday_validation_selects_on_first_half_and_scores_second_half():
    prior_sunday = date(2026, 1, 4)
    daily = {prior_sunday: 100.0}
    for day in range(1, 85):
        current_day = prior_sunday + timedelta(days=day)
        previous = daily[current_day - timedelta(days=1)]
        factor = 1.02 if current_day.weekday() == 1 else (0.8 if current_day.weekday() == 2 else 1.0)
        daily[current_day] = previous * factor

    result = weekly_forecast(daily)
    validation = result["weekday_validation"]

    assert validation["weekday"] == 1
    assert validation["train_median_pct"] > 0
    assert abs(result["weekdays"][2]["median_pct"]) > validation["train_median_pct"]
    assert validation["test_median_pct"] == pytest.approx(validation["train_median_pct"])
    assert validation["test_count"] == 6
    assert validation["positive_count"] == 6


def test_gaps_and_invalid_prices_do_not_create_weekly_windows():
    start = date(2026, 1, 1)
    daily = {start + timedelta(days=day): 100.0 for day in range(15)}
    del daily[start + timedelta(days=6)]
    daily[start + timedelta(days=14)] = float("nan")

    result = weekly_forecast(daily)

    assert result["as_of"] == (start + timedelta(days=13)).isoformat()
    assert result["weekly_change_pct"] is None
    assert result["weeks"] == []
    assert result["forecast_pct"] is None
    assert result["status"] == "insufficient_data"


def test_short_history_is_insufficient_and_defaults_to_flat():
    result = weekly_forecast({date(2026, 1, 1): 100.0, date(2026, 1, 8): 110.0})

    assert result["weekly_change_pct"] == pytest.approx(10.0)
    assert result["backtest_count"] == 0
    assert result["model"] == "flat"
    assert result["forecast_pct"] == 0.0
    assert result["baseline_error_pct"] is None
    assert result["model_error_pct"] is None
    assert result["confidence"] == "low"
    assert result["status"] == "insufficient_data"
