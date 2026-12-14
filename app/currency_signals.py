"""Seven-day exchange signals from observed direct pairs on completed UTC days."""

from __future__ import annotations

import asyncio
import json
import math
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from statistics import median
from time import monotonic

import httpx

from app.config import BASE_URL, USER_AGENT
from app.http_client import outbound_httpx_client
from app.market_event_study import event_study
from app.official_market_news import recent_official_news
from app.weekly_market import weekly_forecast


_CACHE = {}
_CACHE_LIMIT = 96
_TRIAL_FRAGMENTS = {"deadly-fate", "victorious-fate", "cowardly-fate"}
_ARCHIVED = {"Fate of the Vaal", "Runes of Aldur", "Forbidden Rites"}
_START_DATES = {
    "Fate of the Vaal": date(2025, 12, 12),
    "Runes of Aldur": date(2026, 5, 29),
    "Forbidden Rites": date(2026, 9, 4),
    "Conquerors of Wraeclast": date(2026, 12, 11),
}
_END_DATES = {
    "Runes of Aldur": date(2026, 12, 11),
    "Forbidden Rites": date(2026, 12, 11),
    "Fate of the Vaal": date(2026, 5, 25),
}


@lru_cache(maxsize=1)
def _archive():
    path = Path(__file__).parent / "resources" / "seasonal_exchange_history.json"
    return json.loads(path.read_text(encoding="utf8"))


def _phase(league, item, quote, last):
    start = _START_DATES.get(league)
    samples = []
    week = None
    if start and last and last >= start:
        age = (last - start).days
        week = age // 7 + 1
        for historical, series in _archive().items():
            prior_start = _START_DATES[historical]
            entry = prior_start + timedelta(days=age)
            exit_day = entry + timedelta(days=7)
            if prior_start >= start or exit_day >= last:
                continue
            pair = series.get(f"{item}/{quote}", {})
            left, right = pair.get(entry.isoformat()), pair.get(exit_day.isoformat())
            if left and right:
                samples.append({"league": historical, "change_pct": 100 * (right / left - 1)})
    return {"week": week, "samples": samples,
            "median_pct": median(row["change_pct"] for row in samples) if samples else None}


async def _json(client, path, **params):
    key = (path, tuple(sorted(params.items())))
    cached = _CACHE.get(key)
    if cached and monotonic() < cached[0]:
        return cached[1]
    response = await client.get(f"{BASE_URL}/poe2/api/economy/{path}", params=params)
    response.raise_for_status()
    payload = response.json()
    if len(_CACHE) >= _CACHE_LIMIT and key not in _CACHE:
        del _CACHE[min(_CACHE, key=lambda k: _CACHE[k][0])]
    _CACHE[key] = (monotonic() + 3600, payload)
    return payload


async def _pair(league, item, quote):
    if item == quote:
        return {}
    category = "Fragments" if item in _TRIAL_FRAGMENTS else "Currency"
    async with outbound_httpx_client(headers={"User-Agent": USER_AGENT}, timeout=8) as client:
        if league not in _ARCHIVED:
            leagues = await _json(client, "leagues")
            if league not in {row["id"] for row in leagues}:
                return {}
        overview = await _json(client, "exchange/current/overview", league=league, type=category)
        slug = next((row["detailsId"] for row in overview.get("items", []) if row["id"] == item), None)
        if not slug:
            return {}
        details = await _json(client, "exchange/current/details", league=league, type=category, id=slug)
        if details.get("item", {}).get("id") != item:
            return {}
        return next((row for row in details.get("pairs", []) if row["id"] == quote), {})


def _daily_values(pair, today):
    prices, volumes = {}, {}
    for row in pair.get("history", []):
        try:
            day = date.fromisoformat(row["timestamp"][:10])
            value = float(row["rate"])
        except (KeyError, TypeError, ValueError):
            continue
        if day >= today or not math.isfinite(value) or value <= 0:
            continue
        prices[day] = value
        volume = row.get("volumePrimaryValue")
        if isinstance(volume, (float, int)) and math.isfinite(volume) and volume >= 0:
            volumes[day] = volume
    return prices, volumes


def _event_activity(events, volumes):
    for row in events:
        day = date.fromisoformat(row["date"])
        before = [volumes.get(day - timedelta(days=n)) for n in range(1, 8)]
        after = [volumes.get(day + timedelta(days=n)) for n in range(1, 8)]
        earlier = [volumes.get(day - timedelta(days=n)) for n in range(8, 15)]
        change = adjusted = None
        if None not in before and None not in after and median(before) > 0:
            change = 100 * (median(after) / median(before) - 1)
            if None not in earlier and median(earlier) > 0:
                adjusted = 100 * (median(after) * median(earlier) / median(before) ** 2 - 1)
        row["activity_change_pct"] = change
        row["activity_adjusted_pct"] = adjusted
        if row["status"] != "measured":
            action = "await_data"
        elif change is not None and adjusted is not None and change < -50 and adjusted < -50:
            action = "reduce_size"
        elif row.get("overlaps_known_events"):
            action = "mixed_events"
        else:
            action = "watch_only"
        row["action_code"] = action


def _activity_ratio(volumes, last):
    """Most recent seven days relative to the preceding three weeks."""
    recent = [v for d, v in volumes.items() if 0 <= (last - d).days < 7]
    prior = [v for d, v in volumes.items() if 7 <= (last - d).days < 28]
    if len(recent) == 7 and len(prior) == 21 and median(prior) > 0:
        return median(recent) / median(prior)
    return None


async def currency_signals(league, currency_id, target):
    today = datetime.now(timezone.utc).date()
    pair, news = await asyncio.gather(
        _pair(league, currency_id, target), recent_official_news(), return_exceptions=True,
    )
    unavailable = isinstance(pair, (httpx.HTTPError, ValueError, KeyError, OSError, RuntimeError))
    if unavailable:
        pair = {}
    if isinstance(pair, BaseException):
        raise pair
    if isinstance(news, Exception):
        news = {"available": False, "items": []}
    prices, volumes = _daily_values(pair, today)
    source = "poe.ninja"
    if unavailable:
        archive = _archive().get(league, {}).get(f"{currency_id}/{target}", {})
        prices = {date.fromisoformat(d): v for d, v in archive.items() if date.fromisoformat(d) < today}
        source = "poe.ninja.archive"
    last = max(prices, default=None)
    weekly = weekly_forecast(prices)
    events = event_study(league, currency_id, target, prices)
    _event_activity(events, volumes)
    events.sort(key=lambda row: row["date"], reverse=True)
    stale = bool(last and (today - last).days > 2)
    activity = _activity_ratio(volumes, last) if last else None
    end = _END_DATES.get(league.removeprefix("HC "))
    recent_event = any(0 <= (today - date.fromisoformat(e["date"])).days < 7 for e in events)
    if not last:
        hint = "insufficient"
    elif stale or unavailable:
        hint = "stale"
    elif end and last + timedelta(days=7) >= end:
        hint = "season_end"
    elif weekly["status"] != "ok":
        hint = "insufficient"
    elif (activity is not None and activity < 0.4) or volumes.get(last) == 0:
        hint = "low_activity"
    elif recent_event:
        hint = "event_watch"
    elif weekly["model"] == "momentum" and weekly["forecast_pct"]:
        hint = "momentum_up" if weekly["forecast_pct"] > 0 else "momentum_down"
    else:
        hint = "no_edge"
    if hint in {"stale", "season_end", "insufficient", "low_activity", "event_watch"}:
        weekly["forecast_pct"] = None
    return {
        "league": league, "currency_id": currency_id, "target": target,
        "as_of": last.isoformat() if last else None, "stale": stale or unavailable, "hint": hint,
        "latest_rate": prices.get(last), "activity_ratio": activity,
        "weekly": weekly, "events": events, "official_news": news,
        "phase": _phase(league, currency_id, target, last), "source": source, "horizon_days": 7,
    }
