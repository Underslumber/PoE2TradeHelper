"""Small, deterministic position sizing policy for divine/chaos trades.

Rates are exalted per asset and ``volumePrimaryValue`` is divine-denominated.
This module is deliberately pure: it consumes supplied history and performs no
I/O, forecasting, or parameter fitting.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from typing import Any


_ASSETS = {"exalted", "divine", "chaos"}
_PHASE_CAPS = {"early": 0.25, "middle": 0.50, "late": 0.25}
_MAX_STALENESS_DAYS = 2
_MIN_TREND_DAYS = 6
_TURNOVER_DAYS = 7
_MAX_PRIOR_TURNOVER_SHARE = 0.05


def _date(value: Any) -> date | None:
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).date()
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc).date() if "T" in value else date.fromisoformat(value[:10])
    except (ValueError, OverflowError):
        return None


def _finite_positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _phase(start: date, day: date) -> str:
    age = (day - start).days
    if age < 14:
        return "early"
    if age < 56:
        return "middle"
    return "late"


def _series(rows: Any, through: date) -> list[dict[str, Any]]:
    """Return one valid observation per day, without looking beyond ``through``."""
    if not isinstance(rows, list):
        return []
    points: dict[date, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        timestamp = _date(row.get("timestamp"))
        rate = _finite_positive(row.get("rate"))
        if timestamp is None or timestamp > through or rate is None:
            continue
        point = {"timestamp": timestamp, "rate": rate}
        volume = row.get("volumePrimaryValue")
        try:
            volume = float(volume)
        except (TypeError, ValueError):
            volume = None
        point["volume"] = volume if volume is not None and math.isfinite(volume) and volume >= 0 else None
        # If providers send multiple rows for a date, the last input row wins.
        points[timestamp] = point
    return [points[key] for key in sorted(points)]


def _latest_and_prior(series: list[dict[str, Any]], as_of: date) -> tuple[dict[str, Any], dict[str, Any]] | None:
    available = [point for point in series if point["timestamp"] <= as_of]
    if not available:
        return None
    latest = available[-1]
    if (as_of - latest["timestamp"]).days > _MAX_STALENESS_DAYS:
        return None
    target = latest["timestamp"] - timedelta(days=7)
    prior = [point for point in available if point["timestamp"] <= target]
    if not prior:
        return None
    prior_point = prior[-1]
    span = (latest["timestamp"] - prior_point["timestamp"]).days
    if not _MIN_TREND_DAYS <= span <= 8:
        return None
    return latest, prior_point


def _relative_return(now: float, before: float) -> float:
    return now / before - 1.0


def _result(
    *, asset: str, allocation: float, reason: str, phase: str, known_rate: float | None,
    max_units: int, spread_pct: float,
) -> dict[str, Any]:
    return {
        "asset": asset,
        "allocation": max(0.0, min(1.0, float(allocation))),
        "reason": reason,
        "phase": phase,
        "known_rate": known_rate,
        "max_units": max(0, int(max_units)),
        "spread_pct": spread_pct,
    }


def decide(
    histories: dict[str, list[dict[str, Any]]],
    start: str,
    day: str,
    capital: float,
    spread_pct: float,
    holding: str = "exalted",
    blocked: bool = False,
) -> dict[str, Any]:
    """Recommend at most one asset and a conservative target position.

    ``capital`` is portfolio NAV in exalted. `spread_pct` is the full quoted
    spread percent; the hurdle is the exact round-trip return implied by half
    spread on each side. The 7-day trend uses completed observations only.
    Divine must beat exalted; chaos must beat both exalted and divine. Exalted is
    the cash remainder. Position size is
    capped by the phase NAV limit and 5% of the previous seven days' turnover.

    A zero-allocation result with a non-action reason is not an instruction to
    liquidate an existing position. The caller has no current unit count here.
    """
    start_day, advice_day = _date(start), _date(day)
    safe_holding = holding if holding in _ASSETS else "exalted"
    try:
        nav = float(capital)
        spread = float(spread_pct)
    except (TypeError, ValueError):
        nav, spread = math.nan, math.nan
    phase = _phase(start_day, advice_day) if start_day and advice_day else "early"
    spread_out = spread if math.isfinite(spread) and spread >= 0 else 0.0

    if blocked:
        return _result(asset=safe_holding, allocation=0, reason="blocked", phase=phase,
                       known_rate=1.0 if safe_holding == "exalted" else None,
                       max_units=0, spread_pct=spread_out)
    if (start_day is None or advice_day is None or advice_day < start_day
            or not math.isfinite(nav) or nav <= 0
            or not math.isfinite(spread) or spread < 0 or spread > 100
            or not isinstance(histories, dict) or holding not in _ASSETS):
        return _result(asset=safe_holding, allocation=0, reason="invalid_input", phase=phase,
                       known_rate=1.0 if safe_holding == "exalted" else None,
                       max_units=0, spread_pct=spread_out)

    # A request for day D is advice as of the start of D; observations stamped D
    # are not available yet, even if the caller supplied them.
    cutoff_day = advice_day - timedelta(days=1)
    normalized = {asset: _series(histories.get(asset), cutoff_day) for asset in ("divine", "chaos")}
    windows = {asset: _latest_and_prior(series, advice_day) for asset, series in normalized.items()}
    divine_window = windows["divine"]
    if divine_window is None:
        reason = "stale_history" if normalized["divine"] and cutoff_day - normalized["divine"][-1]["timestamp"] > timedelta(days=_MAX_STALENESS_DAYS) else "insufficient_history"
        return _result(asset=safe_holding, allocation=0, reason=reason, phase=phase,
                       known_rate=None if safe_holding != "exalted" else 1.0,
                       max_units=0, spread_pct=spread_out)

    divine_now, divine_before = divine_window
    divine_return = _relative_return(divine_now["rate"], divine_before["rate"])
    chaos_window = windows["chaos"]
    chaos_return = None
    chaos_relative_to_divine = None
    if chaos_window is not None:
        chaos_now, chaos_before = chaos_window
        # Align the divine benchmark to chaos's own comparison dates. This
        # avoids comparing different market weeks when one series is sparse.
        def at_or_before(series: list[dict[str, Any]], point_day: date) -> dict[str, Any] | None:
            eligible = [point for point in series if point["timestamp"] <= point_day]
            if not eligible or (point_day - eligible[-1]["timestamp"]).days > 1:
                return None
            return eligible[-1]

        divine_at_now = at_or_before(normalized["divine"], chaos_now["timestamp"])
        divine_at_before = at_or_before(normalized["divine"], chaos_before["timestamp"])
        if divine_at_now and divine_at_before:
            chaos_return = _relative_return(chaos_now["rate"], chaos_before["rate"])
            chaos_relative_to_divine = _relative_return(
                chaos_now["rate"] / divine_at_now["rate"],
                chaos_before["rate"] / divine_at_before["rate"],
            )

    hurdle = (1 + spread / 200) / (1 - spread / 200) - 1 if spread < 200 else math.inf
    current_rate = 1.0 if safe_holding == "exalted" else (
        divine_now["rate"] if safe_holding == "divine" else
        (chaos_window[0]["rate"] if chaos_window else None)
    )
    if safe_holding != "exalted":
        held_window = divine_window if safe_holding == "divine" else chaos_window
        if held_window is None:
            return _result(asset=safe_holding, allocation=0, reason="insufficient_history", phase=phase,
                           known_rate=None, max_units=0, spread_pct=spread_out)
        held_latest, held_prior = held_window
        held_return = _relative_return(held_latest["rate"], held_prior["rate"])
        if held_return < -hurdle:
            if held_latest["volume"] is None or held_latest["volume"] <= 0:
                return _result(asset=safe_holding, allocation=0, reason="insufficient_history", phase=phase,
                               known_rate=held_latest["rate"], max_units=0, spread_pct=spread_out)
            # On an exit, known_rate describes the held asset being sold.
            return _result(asset="exalted", allocation=0, reason="exit_to_cash", phase=phase,
                           known_rate=held_latest["rate"], max_units=0, spread_pct=spread_out)
        if safe_holding == "divine":
            if (chaos_return is not None and chaos_relative_to_divine is not None
                    and min(chaos_return, chaos_relative_to_divine) > hurdle):
                if held_latest["volume"] is None or held_latest["volume"] <= 0:
                    return _result(asset=safe_holding, allocation=0, reason="insufficient_history", phase=phase,
                                   known_rate=held_latest["rate"], max_units=0, spread_pct=spread_out)
                gross_edge, asset, rate = min(chaos_return, chaos_relative_to_divine), "chaos", chaos_window[0]["rate"]
            else:
                return _result(asset=safe_holding, allocation=0, reason="hold_current", phase=phase,
                               known_rate=current_rate, max_units=0, spread_pct=spread_out)
        elif safe_holding == "chaos":
            divine_vs_chaos = (1 / (1 + chaos_relative_to_divine) - 1
                               if chaos_relative_to_divine is not None else None)
            if divine_vs_chaos is not None and divine_return > hurdle and divine_vs_chaos > hurdle:
                if held_latest["volume"] is None or held_latest["volume"] <= 0:
                    return _result(asset=safe_holding, allocation=0, reason="insufficient_history", phase=phase,
                                   known_rate=held_latest["rate"], max_units=0, spread_pct=spread_out)
                gross_edge, asset, rate = min(divine_return, divine_vs_chaos), "divine", divine_now["rate"]
            else:
                return _result(asset=safe_holding, allocation=0, reason="hold_current", phase=phase,
                               known_rate=current_rate, max_units=0, spread_pct=spread_out)
    else:
        candidates = [(divine_return, "divine", divine_now["rate"])]
        if chaos_return is not None and chaos_relative_to_divine is not None:
            candidates.append((min(chaos_return, chaos_relative_to_divine), "chaos", chaos_window[0]["rate"]))
        gross_edge, asset, rate = max(candidates, key=lambda item: item[0])
        if gross_edge <= 0:
            return _result(asset="exalted", allocation=0, reason="no_edge", phase=phase,
                           known_rate=1.0, max_units=0, spread_pct=spread_out)
        if gross_edge <= hurdle:
            return _result(asset="exalted", allocation=0, reason="spread_exceeds_edge", phase=phase,
                           known_rate=1.0, max_units=0, spread_pct=spread_out)

    # Liquidity uses only volume observations strictly before the quoted price
    # date. Convert divine-denominated turnover into exalted via prior divine
    # rates; a missing prior sample cannot be filled with a future observation.
    asset_series = normalized[asset]
    latest_asset = windows.get(asset)
    if latest_asset is None or latest_asset[0]["volume"] is None or latest_asset[0]["volume"] <= 0:
        return _result(asset=safe_holding, allocation=0, reason="insufficient_history", phase=phase,
                       known_rate=current_rate, max_units=0, spread_pct=spread_out)
    latest_asset_day = latest_asset[0]["timestamp"]
    cutoff = latest_asset_day - timedelta(days=1)
    period_start = cutoff - timedelta(days=_TURNOVER_DAYS - 1)
    divine_by_day = {point["timestamp"]: point["rate"] for point in normalized["divine"]}
    turnover = []
    for point in asset_series:
        point_day = point["timestamp"]
        if not period_start <= point_day <= cutoff or point["volume"] is None:
            continue
        prior_divine = [d for d in divine_by_day if d <= point_day]
        if prior_divine:
            turnover.append(point["volume"] * divine_by_day[max(prior_divine)])
    if len(turnover) < 3 or sum(turnover) <= 0:
        return _result(asset=safe_holding, allocation=0, reason="insufficient_history", phase=phase,
                       known_rate=1.0 if safe_holding == "exalted" else None,
                       max_units=0, spread_pct=spread_out)

    turnover_cap_ex = sum(turnover) * _MAX_PRIOR_TURNOVER_SHARE
    phase_cap_ex = nav * _PHASE_CAPS[phase]
    target_ex = min(phase_cap_ex, turnover_cap_ex)
    ask = rate * (1 + spread / 200)
    units = int(math.floor(target_ex / ask)) if ask > 0 else 0
    if units < 1:
        return _result(asset=safe_holding, allocation=0,
                       reason="position_too_small" if safe_holding == "exalted" else "hold_current",
                       phase=phase,
                       known_rate=1.0 if safe_holding == "exalted" else current_rate,
                       max_units=0, spread_pct=spread_out)
    allocation = target_ex / nav
    return _result(asset=asset, allocation=allocation, reason="position_sized", phase=phase,
                   known_rate=rate, max_units=units, spread_pct=spread_out)
