"""Read recent PoE2 patch and announcement headlines from GGG's forums."""

from __future__ import annotations

import asyncio
import copy
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from app.http_client import outbound_httpx_client

_FORUMS = {
    "patch_notes": "https://www.pathofexile.com/forum/view-forum/2212",
    "announcements": "https://www.pathofexile.com/forum/view-forum/2211",
}
_STEAM_NEWS_URL = "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/"
_STEAM_APP_ID = 2694490
_CACHE_TTL = timedelta(minutes=15)
_MAX_STALE = timedelta(days=2)
_MAX_AGE = timedelta(days=120)
_MAX_PAGE_BYTES = 1_000_000
_MAX_ITEMS_PER_FORUM = 12
_FAILURE_COOLDOWN = timedelta(minutes=1)
_USER_AGENT = "PoE2TradeHelper/0.3 (official PoE2 forum reader)"

_POE2_TITLE = re.compile(r"\b(?:poe\s*2|path of exile 2)\b", re.IGNORECASE)
_PATCH_TITLE = re.compile(r"\b(?:patch notes?|hotfix(?:es)?|restartless patch)\b", re.IGNORECASE)
_ANNOUNCEMENT_TITLE = re.compile(
    r"\b(?:patch notes?|league|item(?:s)?|currency|trade|economy|balance|gameplay|"
    r"full reveal|full release|faq|expansion)\b",
    re.IGNORECASE,
)
_ANNOUNCEMENT_PROMO_TITLE = re.compile(
    r"\b(?:microtransactions?|supporter packs?|cosmetics?|merchandise|sale|"
    r"registration|exclusive rewards|guide video|competition|twitch drops?|"
    r"soundtrack|death recap|steam deck)\b",
    re.IGNORECASE,
)
_POSTED_DATE = re.compile(
    r"^(?P<posted>[A-Z][a-z]{2} \d{1,2}, \d{4}, \d{1,2}:\d{2}:\d{2} [AP]M)"
)

_cached_payload: dict[str, Any] | None = None
_cached_at: datetime | None = None
_failure_until: datetime | None = None
_refresh_lock = asyncio.Lock()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _sort_timestamp(value: datetime) -> datetime:
    # GGG forum listings omit a timezone. Normalize only the ordering key;
    # keep their displayed publication time unchanged in the returned item.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _official_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme == "https" and parsed.hostname == "www.pathofexile.com"


def _parse_forum_date(value: str | None) -> tuple[datetime, str] | None:
    if not value:
        return None
    match = _POSTED_DATE.search(value.strip().lstrip(", "))
    if not match:
        return None
    displayed = match.group("posted")
    try:
        parsed = datetime.strptime(displayed, "%b %d, %Y, %I:%M:%S %p")
    except ValueError:
        return None
    return parsed, displayed


def _forum_items(
    content: bytes,
    *,
    forum_kind: str,
    page_url: str,
    now: datetime,
) -> list[tuple[datetime, dict[str, Any]]]:
    if len(content) > _MAX_PAGE_BYTES:
        raise ValueError("official forum page exceeded size limit")
    soup = BeautifulSoup(content, "html.parser")
    page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
    expected_label = "Patch Notes" if forum_kind == "patch_notes" else "Announcements"
    if expected_label.casefold() not in page_title.casefold():
        raise ValueError("official forum category metadata missing")

    cutoff = (now - _MAX_AGE).replace(tzinfo=None)
    output: list[tuple[datetime, dict[str, Any]]] = []
    seen_urls: set[str] = set()
    for row in soup.select("tr"):
        thread = row.select_one("td.thread")
        title_link = thread.select_one(".thread_title .title a[href]") if thread else None
        posted_node = thread.select_one(".postBy .post_date") if thread else None
        if not title_link or not posted_node:
            continue

        title = re.sub(r"\s+", " ", title_link.get_text(" ", strip=True)).strip()[:240]
        href = title_link.get("href", "").strip()
        source_url = str(httpx.URL(page_url).join(href))
        parsed_date = _parse_forum_date(posted_node.get_text(" ", strip=True))
        if not title or not parsed_date or not _official_url(source_url):
            continue
        posted, displayed = parsed_date
        if posted < cutoff or posted > now.replace(tzinfo=None) + timedelta(days=1):
            continue
        if source_url in seen_urls:
            continue

        if forum_kind == "patch_notes":
            if not _PATCH_TITLE.search(title):
                continue
        else:
            # Forum 2211 is not exclusively PoE2. Require the game in the
            # official headline and skip obvious shop/promotional posts.
            if not _POE2_TITLE.search(title) or not _ANNOUNCEMENT_TITLE.search(title):
                continue
            if _ANNOUNCEMENT_PROMO_TITLE.search(title):
                continue

        seen_urls.add(source_url)
        output.append(
            (
                posted,
                {
                    "date": posted.date().isoformat(),
                    "published_at": displayed,
                    "source_url": source_url,
                    "title": title,
                    "type": forum_kind,
                    "classification": "unclassified_external_news",
                    "numeric_effect": None,
                    "poe2_only": True,
                },
            )
        )
        if len(output) >= _MAX_ITEMS_PER_FORUM:
            break
    return output


def _unavailable(*, checked_at: str | None = None) -> dict[str, Any]:
    return {
        "available": False,
        "checked_at": checked_at,
        "sources": {
            key: {"available": False, "source_url": url} for key, url in _FORUMS.items()
        } | {"steam": {"available": False, "source_url": _STEAM_NEWS_URL, "appid": _STEAM_APP_ID}},
        "items": [],
        "stale": False,
        "error": "official_news_unavailable",
    }


def _cached_or_unavailable(now: datetime) -> dict[str, Any]:
    if _cached_payload is not None and _cached_at is not None and now - _cached_at <= _MAX_STALE:
        payload = copy.deepcopy(_cached_payload)
        payload["stale"] = True
        payload["refresh_error"] = "official_news_refresh_failed"
        return payload
    return _unavailable(checked_at=now.isoformat())


async def _fetch_forum(forum_kind: str, page_url: str, now: datetime) -> tuple[str, list[tuple[datetime, dict[str, Any]]]]:
    async with outbound_httpx_client(
        headers={"User-Agent": _USER_AGENT, "Accept": "text/html"},
        timeout=httpx.Timeout(4.0, connect=2.0),
        follow_redirects=True,
        proxy_group="default",
    ) as client:
        response = await client.get(page_url)
    response.raise_for_status()
    final_url = str(response.url)
    if not _official_url(final_url):
        raise ValueError("official forum redirected outside pathofexile.com")
    content_type = response.headers.get("content-type", "").casefold()
    if "text/html" not in content_type:
        raise ValueError("official forum response was not HTML")
    return forum_kind, _forum_items(response.content, forum_kind=forum_kind, page_url=page_url, now=now)


def _steam_items(payload: dict[str, Any], *, now: datetime) -> list[tuple[datetime, dict[str, Any]]]:
    appnews = payload.get("appnews")
    if not isinstance(appnews, dict) or appnews.get("appid") != _STEAM_APP_ID:
        raise ValueError("Steam news app metadata did not match PoE2")
    newsitems = appnews.get("newsitems")
    if not isinstance(newsitems, list):
        raise ValueError("Steam news items missing")

    cutoff = now - _MAX_AGE
    output: list[tuple[datetime, dict[str, Any]]] = []
    seen: set[str] = set()
    for raw in newsitems:
        if not isinstance(raw, dict):
            continue
        if raw.get("appid") != _STEAM_APP_ID or raw.get("feedname") != "steam_community_announcements":
            continue
        title = re.sub(r"\s+", " ", str(raw.get("title") or "")).strip()[:240]
        source_url = str(raw.get("url") or "").strip()
        parsed_url = urlparse(source_url)
        if parsed_url.scheme != "https" or parsed_url.hostname not in {
            "steamstore-a.akamaihd.net",
            "store.steampowered.com",
            "steamcommunity.com",
        }:
            continue
        if not title or source_url in seen:
            continue
        try:
            posted = datetime.fromtimestamp(int(raw.get("date")), tz=timezone.utc)
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        if posted < cutoff or posted > now + timedelta(days=1):
            continue

        if _PATCH_TITLE.search(title):
            item_type = "patch_notes"
        elif _ANNOUNCEMENT_TITLE.search(title) and not _ANNOUNCEMENT_PROMO_TITLE.search(title):
            item_type = "announcements"
        else:
            continue
        seen.add(source_url)
        output.append(
            (
                posted,
                {
                    "date": posted.date().isoformat(),
                    "published_at": posted.isoformat(),
                    "source_url": source_url,
                    "title": title,
                    "type": item_type,
                    "classification": "unclassified_external_news",
                    "numeric_effect": None,
                    "poe2_only": True,
                    "source_metadata": {
                        "provider": "steam",
                        "appid": _STEAM_APP_ID,
                        "feedname": "steam_community_announcements",
                    },
                },
            )
        )
    output.sort(key=lambda pair: pair[0], reverse=True)
    return output


async def _fetch_steam(now: datetime) -> list[tuple[datetime, dict[str, Any]]]:
    async with outbound_httpx_client(
        headers={"User-Agent": _USER_AGENT, "Accept": "application/json"},
        timeout=httpx.Timeout(4.0, connect=2.0),
        follow_redirects=True,
        proxy_group="default",
    ) as client:
        response = await client.get(
            _STEAM_NEWS_URL,
            params={"appid": _STEAM_APP_ID, "count": 100, "maxlength": 1, "feeds": "steam_community_announcements"},
        )
    response.raise_for_status()
    if urlparse(str(response.url)).hostname != "api.steampowered.com":
        raise ValueError("Steam news request redirected outside api.steampowered.com")
    if len(response.content) > _MAX_PAGE_BYTES:
        raise ValueError("Steam news response exceeded size limit")
    return _steam_items(response.json(), now=now)


async def recent_official_news() -> dict[str, Any]:
    """Return recent PoE2-only GGG forum patch notes and announcements."""
    global _cached_payload, _cached_at, _failure_until

    now = _utc_now()
    if _cached_payload is not None and _cached_at is not None and now - _cached_at < _CACHE_TTL:
        return copy.deepcopy(_cached_payload)
    if _failure_until is not None and now < _failure_until:
        return _cached_or_unavailable(now)

    async with _refresh_lock:
        now = _utc_now()
        if _cached_payload is not None and _cached_at is not None and now - _cached_at < _CACHE_TTL:
            return copy.deepcopy(_cached_payload)
        if _failure_until is not None and now < _failure_until:
            return _cached_or_unavailable(now)

        try:
            results = await asyncio.wait_for(
                asyncio.gather(
                    *(
                        _fetch_forum(kind, url, now)
                        for kind, url in _FORUMS.items()
                    ),
                    _fetch_steam(now),
                    return_exceptions=True,
                ),
                timeout=5.0,
            )
        except asyncio.TimeoutError:
            results = [asyncio.TimeoutError()] * (len(_FORUMS) + 1)

        checked_at = _utc_now()
        sources: dict[str, Any] = {}
        selected: list[tuple[datetime, dict[str, Any]]] = []
        for index, kind in enumerate((*_FORUMS.keys(), "steam")):
            result = results[index]
            if isinstance(result, BaseException):
                sources[kind] = {
                    "available": False,
                    "source_url": _STEAM_NEWS_URL if kind == "steam" else _FORUMS[kind],
                    "error": "source_unavailable",
                }
                continue
            if kind == "steam":
                entries = result
                source = {"available": True, "source_url": _STEAM_NEWS_URL, "appid": _STEAM_APP_ID}
            else:
                returned_kind, entries = result
                source = {"available": True, "source_url": _FORUMS[returned_kind]}
            sources[kind] = source
            selected.extend(entries)

        available = any(source.get("available") for source in sources.values())
        if not available:
            _failure_until = now + _FAILURE_COOLDOWN
            return _cached_or_unavailable(now)

        selected.sort(key=lambda pair: _sort_timestamp(pair[0]), reverse=True)
        payload = {
            "available": True,
            "checked_at": checked_at.isoformat(),
            "sources": sources,
            "items": [item for _posted, item in selected[:20]],
            "stale": False,
        }
        _cached_payload = payload
        _cached_at = checked_at
        _failure_until = None
        return copy.deepcopy(payload)
