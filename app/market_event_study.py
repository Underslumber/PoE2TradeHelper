"""Curated public PoE2 events and cautious descriptive price reactions.

Event dates are the date the information became public or the game update went
live, not a guessed date inferred from patch numbering.  Price reactions are
descriptive associations; this module does not make causal claims.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any, Mapping


# Dates and source publication dates were checked against GGG's official
# YouTube/news posts. `market_leagues` identifies the PoE2 economies that
# existed and could plausibly react to the event; an economy does not exist
# before its league starts.
_EVENTS: tuple[dict[str, Any], ...] = (
    {
        "market_leagues": ("Fate of the Vaal",),
        "date": "2025-11-27",
        "publication_date": "2025-11-27",
        "launch_date": "2025-12-12",
        "event_phase": "announced",
        "title_en": "Fate of the Vaal teaser published; reveal scheduled for Dec 4",
        "title_ru": "Опубликован тизер «Судьбы ваал»; показ назначен на 4 декабря",
        "channel": "GGG YouTube — teaser",
        "source_url": "https://www.youtube.com/watch?v=sxw3m5FyB68",
    },
    {
        "market_leagues": ("Fate of the Vaal",),
        "date": "2025-12-04",
        "publication_date": "2025-12-04",
        "launch_date": "2025-12-12",
        "event_phase": "announced",
        "title_en": "The Last of the Druids and Fate of the Vaal content reveal",
        "title_ru": "Показ The Last of the Druids и «Судьбы ваал»",
        "channel": "GGG YouTube — reveal",
        "source_url": "https://www.youtube.com/watch?v=7nH1hHyzUSk",
    },
    {
        "market_leagues": ("Fate of the Vaal",),
        "date": "2025-12-12",
        "publication_date": "2025-12-04",
        "launch_date": "2025-12-12",
        "event_phase": "deployed",
        "title_en": "The Last of the Druids (0.4.0) and Fate of the Vaal launch",
        "title_ru": "Выход The Last of the Druids (0.4.0) и «Судьбы ваал»",
        "channel": "GGG — game update",
        "source_url": "https://www.youtube.com/watch?v=7nH1hHyzUSk",
    },
    {
        "market_leagues": ("Fate of the Vaal",),
        "date": "2025-12-18",
        "publication_date": "2025-12-18",
        "launch_date": None,
        "event_phase": "announced",
        "title_en": "0.4.0c: high-level Temple workbenches appear more often",
        "title_ru": "0.4.0c: высокоуровневые верстаки Храма появляются чаще",
        "channel": "GGG forum — patch notes",
        "source_url": "https://www.pathofexile.com/forum/view-thread/3893204",
        "trade_relevance": "At high Temple levels, Exalted, Regal and Alchemy workbenches appear up to 50% more often; other room/reward frequencies also changed.",
    },
    {
        "market_leagues": ("Fate of the Vaal",),
        "date": "2026-04-22",
        "publication_date": "2026-04-22",
        "launch_date": "2026-05-29",
        "event_phase": "announced",
        "title_en": "Return of the Ancients teaser published; GGG Live date announced",
        "title_ru": "Опубликован тизер «Возвращения древних» и объявлена дата GGG Live",
        "channel": "GGG YouTube — teaser",
        "source_url": "https://www.youtube.com/watch?v=tqb4pk3bkbs",
    },
    {
        "market_leagues": ("Fate of the Vaal",),
        "date": "2026-05-07",
        "publication_date": "2026-05-07",
        "launch_date": "2026-05-29",
        "event_phase": "live_announcement",
        "title_en": "GGG Live reveals Return of the Ancients and Runes of Aldur",
        "title_ru": "На GGG Live представили «Возвращение древних» и «Руны Алдура»",
        "channel": "GGG Live — livestream / reveal",
        "source_url": "https://www.pathofexile.com/forum/view-thread/3929238",
    },
    {
        "market_leagues": ("Runes of Aldur",),
        "date": "2026-05-29",
        "publication_date": "2026-05-03",
        "launch_date": "2026-05-29",
        "event_phase": "deployed",
        "title_en": "Return of the Ancients (0.5.0) and Runes of Aldur launch",
        "title_ru": "Выход «Возвращения древних» (0.5.0) и лиги «Руны Алдура»",
        "channel": "GGG — game update",
        "source_url": "https://www.youtube.com/watch?v=y320TPooDs8",
    },
    {
        "market_leagues": ("Runes of Aldur",),
        "date": "2026-06-18",
        "publication_date": "2026-06-18",
        "launch_date": "2026-06-18",
        "event_phase": "deployed",
        "title_en": "0.5.3: Grand Expedition chests improved; Runic monster rewards increased",
        "title_ru": "0.5.3: усилены сундуки Большой экспедиции и награды рунных монстров",
        "channel": "GGG Steam — patch notes / deployment notice",
        "source_url": "https://steamcommunity.com/games/2694490/announcements/detail/716782312047512352",
        "trade_relevance": "Grand Expedition chests shift toward Currency/Unique/Waystone rewards; Runic monster rewards were significantly increased.",
    },
    {
        "market_leagues": ("Runes of Aldur",),
        "date": "2026-06-24",
        "publication_date": "2026-06-24",
        "launch_date": "2026-06-25",
        "event_phase": "announced",
        "title_en": "0.5.4 preview announces a new Atziri's Temple currency",
        "title_ru": "Анонс 0.5.4: новая валюта Храма Ацири",
        "channel": "GGG YouTube — patch preview",
        "source_url": "https://www.youtube.com/watch?v=OtJGXA6u054",
        "trade_relevance": "The preview announced new Temple currency; the later patch adds four Orbs of Sacrifice to Atziri's Vault drops.",
    },
    {
        "market_leagues": ("Runes of Aldur", "Forbidden Rites"),
        "date": "2026-08-25",
        "publication_date": "2026-08-25",
        "launch_date": None,
        "title_en": "Path of Exile 2 full release date announced at Gamescom: Dec 11",
        "title_ru": "На Gamescom объявлена дата полной версии Path of Exile 2: 11 декабря",
        "channel": "Gamescom / GGG external announcement",
        "source_url": "https://www.youtube.com/watch?v=BwYNNQJO-AE",
    },
    {
        "market_leagues": ("Runes of Aldur", "Forbidden Rites"),
        "date": "2026-08-27",
        "publication_date": "2026-08-27",
        "launch_date": "2026-09-04",
        "event_phase": "live_announcement",
        "title_en": "Forbidden Rites event league and Duelist revealed",
        "title_ru": "Представлены лига-событие «Запретные обряды» и Дуелист",
        "channel": "GGG Live — livestream / reveal",
        "source_url": "https://www.youtube.com/watch?v=WMo3RYyr4vY",
    },
    {
        "market_leagues": ("Runes of Aldur", "Forbidden Rites"),
        "date": "2026-09-02",
        "publication_date": "2026-09-02",
        "launch_date": "2026-09-04",
        "event_phase": "announced",
        "title_en": "0.5.5: up to two continuations per Inscribed Ultimatum can award different Trialmaster Fragments",
        "title_ru": "0.5.5: два продолжения Вписанного ультиматума могут дать разные Фрагменты Хозяина испытаний",
        "channel": "GGG forum — patch notes",
        "source_url": "https://www.pathofexile.com/forum/view-thread/4000864",
        "trade_relevance": "A completed 10-Trial Inscribed Ultimatum can be continued twice without another entry item; each successful continuation awards a different Trialmaster Fragment.",
    },
    {
        "market_leagues": ("Runes of Aldur", "Forbidden Rites"),
        "date": "2026-09-04",
        "publication_date": "2026-08-27",
        "launch_date": "2026-09-04",
        "event_phase": "deployed",
        "title_en": "Forbidden Rites (0.5.5) event league launches",
        "title_ru": "Запуск лиги-события «Запретные обряды» (0.5.5)",
        "channel": "GGG — game update",
        "source_url": "https://www.pathofexile.com/forum/view-thread/4000864",
    },
    {
        "market_leagues": ("Runes of Aldur", "Forbidden Rites"),
        "date": "2026-11-06",
        "publication_date": "2026-11-06",
        "launch_date": "2026-12-11",
        "event_phase": "live_announcement",
        "title_en": "ExileCon 2026: Path of Exile 2 1.0 full reveal",
        "title_ru": "ExileCon 2026: полный показ Path of Exile 2 версии 1.0",
        "channel": "ExileCon — official GGG livestream",
        "source_url": "https://www.youtube.com/watch?v=8FKW2rKJyxA",
        "event_class": "poe2_full_release_reveal",
        "event_scope": "poe2_market_event",
        "trade_relevance": "1.0/full-release information may alter end-of-league market expectations; no causal effect is assumed.",
    },
    {
        "market_leagues": ("Conquerors of Wraeclast",),
        "date": "2026-12-11",
        "publication_date": "2026-11-06",
        "launch_date": "2026-12-11",
        "event_phase": "deployed",
        "title_en": "Path of Exile 2 Full Release (1.0) and Conquerors of Wraeclast launch",
        "title_ru": "Выход полной версии Path of Exile 2 (1.0) и лиги «Завоеватели Рэкласта»",
        "channel": "GGG — game update",
        "source_url": "https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/1851729137124912",
    },
)

_LEAGUE_STARTS = {
    "Fate of the Vaal": date(2025, 12, 12),
    "Runes of Aldur": date(2026, 5, 29),
    "Forbidden Rites": date(2026, 9, 4),
    "Conquerors of Wraeclast": date(2026, 12, 11),
}
_WINDOW_DAYS = 7


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).date() if value.tzinfo else value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _daily_points(daily: Mapping[Any, Any]) -> dict[date, float]:
    points: dict[date, float] = {}
    for raw_day, raw_value in daily.items():
        day = _as_date(raw_day)
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            continue
        if day is not None and math.isfinite(value) and value > 0:
            points[day] = value
    return points


def _blank_measurement(status: str, reason: str) -> dict[str, Any]:
    return {
        "status": status,
        "day_change_pct": None,
        "day_change_observations": 0,
        "day_change_required": 2,
        "change_pct": None,
        "pretrend_pct": None,
        "adjusted_pct": None,
        "pre_observations": 0,
        "post_observations": 0,
        "pre_required": _WINDOW_DAYS + 1,
        "post_required": _WINDOW_DAYS + 1,
        "reason": reason,
    }


def _measure(event_day: date, points: dict[date, float], latest_day: date) -> dict[str, Any]:
    first_pre = date.fromordinal(event_day.toordinal() - _WINDOW_DAYS - 1)
    last_pre = date.fromordinal(event_day.toordinal() - 1)
    first_post = event_day
    last_post = date.fromordinal(event_day.toordinal() + _WINDOW_DAYS)
    pre_days = [date.fromordinal(first_pre.toordinal() + offset) for offset in range(_WINDOW_DAYS + 1)]
    post_days = [date.fromordinal(first_post.toordinal() + offset) for offset in range(_WINDOW_DAYS + 1)]
    pre_values = [points.get(day) for day in pre_days]
    post_values = [points.get(day) for day in post_days]
    pre_count = sum(value is not None for value in pre_values)
    post_count = sum(value is not None for value in post_values)
    previous_value = points.get(date.fromordinal(event_day.toordinal() - 1))
    event_value = points.get(event_day)
    day_change_observations = int(previous_value is not None) + int(event_value is not None)
    day_change_pct = (
        round((event_value / previous_value - 1) * 100, 4)
        if previous_value is not None and event_value is not None
        else None
    )

    if latest_day < last_post:
        result = _blank_measurement("pending", "Waiting for the complete 7-day post-event window.")
        result.update(
            pre_observations=pre_count,
            post_observations=post_count,
            day_change_pct=day_change_pct,
            day_change_observations=day_change_observations,
        )
        return result

    if pre_count != len(pre_days) or post_count != len(post_days):
        missing_pre = [day.isoformat() for day, value in zip(pre_days, pre_values) if value is None]
        missing_post = [day.isoformat() for day, value in zip(post_days, post_values) if value is None]
        result = _blank_measurement(
            "censored",
            "Incomplete daily windows; no reaction estimate is reported. "
            f"Missing pre dates: {', '.join(missing_pre) or 'none'}; "
            f"missing post dates: {', '.join(missing_post) or 'none'}.",
        )
        result.update(
            pre_observations=pre_count,
            post_observations=post_count,
            day_change_pct=day_change_pct,
            day_change_observations=day_change_observations,
        )
        return result

    # Each window has eight daily prices, which define seven daily returns.
    # Compare multiplicative returns so the prior trend is removed on the same
    # scale as the measured post-event move.
    pretrend = pre_values[-1] / pre_values[0] - 1  # type: ignore[operator]
    change = post_values[-1] / post_values[0] - 1  # type: ignore[operator]
    adjusted = (1 + change) / (1 + pretrend) - 1
    return {
        "status": "measured",
        "day_change_pct": day_change_pct,
        "day_change_observations": day_change_observations,
        "day_change_required": 2,
        "change_pct": round(change * 100, 4),
        "pretrend_pct": round(pretrend * 100, 4),
        "adjusted_pct": round(adjusted * 100, 4),
        "pre_observations": pre_count,
        "post_observations": post_count,
        "pre_required": len(pre_days),
        "post_required": len(post_days),
        "reason": None,
    }


def event_study(league: str, item: str, quote: str, daily: dict[date, float]) -> list[dict[str, Any]]:
    """Return event rows for a PoE2 league with cautious 7-day reactions.

    `date` is the event/publication date used for the market window.  The
    separate `publication_date` and `launch_date` fields make announcement
    timing distinguishable from an update's release date.  Reactions compare
    seven-day endpoint returns after and before the event; the adjusted return
    removes the preceding seven-day multiplicative trend.  Full eight-point
    daily windows are required on both sides, preventing sparse or singleton
    observations from becoming signals.
    """
    points = _daily_points(daily)
    latest_day = max(points, default=None)
    league_start = _LEAGUE_STARTS.get(league)
    league_events = [event for event in _EVENTS if league in event["market_leagues"]]
    output: list[dict[str, Any]] = []

    for event in _EVENTS:
        if league not in event["market_leagues"]:
            continue
        event_day = date.fromisoformat(event["date"])
        if item.strip().casefold() == quote.strip().casefold():
            measurement = _blank_measurement(
                "unrelated", "Item and quote are the same currency; this exchange rate cannot measure a market reaction."
            )
        elif league_start is None:
            measurement = _blank_measurement("unrelated", "No curated start date exists for this league.")
        elif event_day < league_start:
            measurement = _blank_measurement(
                "unrelated", "This league's trade economy had not launched on the event date."
            )
        elif latest_day is None:
            measurement = _blank_measurement("censored", "No valid daily price observations were supplied.")
        else:
            measurement = _measure(event_day, points, latest_day)

        overlapping = sorted(
            {
                candidate["date"]
                for candidate in league_events
                if candidate["date"] != event["date"]
                and abs((date.fromisoformat(candidate["date"]) - event_day).days) <= 15
            }
        )

        output.append(
            {
                "date": event["date"],
                "date_timezone": "UTC",
                "publication_date": event["publication_date"],
                "launch_date": event["launch_date"],
                "event_phase": event.get("event_phase", "announced"),
                "title_en": event["title_en"],
                "title_ru": event["title_ru"],
                "source": event["channel"],
                "channel": event["channel"],
                "source_url": event["source_url"],
                "event_class": event.get("event_class", "poe2_announcement_or_update"),
                "overlaps_known_events": bool(overlapping),
                "overlapping_event_dates": overlapping,
                "event_scope": event.get("event_scope", "poe2_market_event"),
                "trade_relevance": event.get("trade_relevance"),
                "interpretation": "Descriptive price association only; this event study does not establish causation.",
                "league": league,
                "item": item,
                "quote": quote,
                "method": "7d endpoint return minus preceding 7d multiplicative trend",
                **measurement,
            }
        )
    return sorted(output, key=lambda row: row["date"])

