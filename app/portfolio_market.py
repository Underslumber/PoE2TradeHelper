"""Inputs shared by the live currency portfolio and its historical replay."""

from datetime import date, datetime, timedelta, timezone

import httpx

from app.currency_signals import _END_DATES, _START_DATES, _pair
from app.market_event_study import _EVENTS
from app.position_advice import decide

PORTFOLIO_ASSETS = ("divine", "chaos")


def market_blocked(league: str, day: date) -> bool:
    """Freeze exchanges on known event days and during the next six days."""
    for event in _EVENTS:
        if league not in event["market_leagues"] or event["publication_date"] >= day.isoformat():
            continue
        age = (day - date.fromisoformat(event["date"])).days
        if 0 <= age < 7:
            return True
    # Both 2026 economies share the publicly announced transition to 1.0.
    end = _END_DATES.get(league)
    return bool(league in ("Runes of Aldur", "Forbidden Rites") and end
                and day > date(2026, 8, 25) and day >= end - timedelta(days=7))


async def portfolio_advice(league: str, capital: float, spread_pct: float, holding: str):
    day = datetime.now(timezone.utc).date()
    start = _START_DATES.get(league)
    histories = {}
    failed = []
    if start:
        for asset in PORTFOLIO_ASSETS:
            try:
                pair = await _pair(league, asset, "exalted")
                histories[asset] = pair.get("history", [])
            except (httpx.HTTPError, OSError, RuntimeError, ValueError, KeyError):
                failed.append(asset)
    result = decide(histories, (start or day).isoformat(), day.isoformat(), capital,
                    spread_pct, holding, blocked=market_blocked(league, day))
    if failed or not start:
        result.update(asset=holding, allocation=0, max_units=0, known_rate=None,
                      reason="insufficient_history")
    return {**result, "day": day.isoformat(), "league": league, "capital": capital,
            "universe": ["exalted", *PORTFOLIO_ASSETS], "failed_sources": failed,
            "source": "poe.ninja", "quote": "exalted"}
