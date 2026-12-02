from __future__ import annotations

import asyncio
import math
import os
import time
from collections.abc import Awaitable, Callable
from typing import Any

MIN_LIMITED_REQUEST_INTERVAL_SECONDS = 0.35
RATE_LIMIT_SAFETY_SECONDS = 0.25
RATE_LIMIT_REMAINING_HEADROOM = 1
MAX_RATE_LIMIT_WAIT_SECONDS = float(os.environ.get("TRADE2_MAX_RATE_LIMIT_WAIT_SECONDS", "8"))
BACKGROUND_INITIAL_DELAY_SECONDS = 1.5
BACKGROUND_DEFAULT_INTERVAL_SECONDS = 1.5
BACKGROUND_WINDOW_CAPACITY = 0.8

_trade2_request_lock: asyncio.Lock | None = None
_trade2_request_lock_loop: asyncio.AbstractEventLoop | None = None
_trade2_next_request_ts_by_route: dict[str, float] = {}
_trade2_background_next_request_ts = 0.0
_trade2_background_interval_seconds = BACKGROUND_DEFAULT_INTERVAL_SECONDS
_trade2_background_intervals: dict[str, float] = {}
_trade2_background_started = False


class Trade2RateLimitWaitError(RuntimeError):
    pass


def _split_header_list(value: Any) -> list[str]:
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _get_header(headers: Any, key: str) -> Any:
    if hasattr(headers, "get"):
        value = headers.get(key)
        if value is not None:
            return value
        lower_key = key.lower()
        for header_key, header_value in getattr(headers, "items", lambda: [])():
            if str(header_key).lower() == lower_key:
                return header_value
    return None


def _parse_retry_after_seconds(value: Any) -> float | None:
    if value is None:
        return None
    try:
        seconds = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return seconds if math.isfinite(seconds) and seconds > 0 else None


def _parse_rate_triplet(value: str) -> tuple[float, float, float] | None:
    parts = value.split(":")
    if len(parts) != 3:
        return None
    try:
        return float(parts[0]), float(parts[1]), float(parts[2])
    except ValueError:
        return None


def trade2_rate_limit_delay(headers: Any) -> float:
    """Return a hard server delay from Retry-After or an active POE restriction."""
    if not headers:
        return 0.0

    delays: list[float] = []
    retry_after = _parse_retry_after_seconds(_get_header(headers, "Retry-After"))
    if retry_after:
        delays.append(retry_after)

    rules = _split_header_list(_get_header(headers, "X-Rate-Limit-Rules"))
    for rule in rules:
        limits = _split_header_list(_get_header(headers, f"X-Rate-Limit-{rule}"))
        states = _split_header_list(_get_header(headers, f"X-Rate-Limit-{rule}-State"))
        for limit_text, state_text in zip(limits, states):
            limit = _parse_rate_triplet(limit_text)
            state = _parse_rate_triplet(state_text)
            if not limit or not state:
                continue
            max_hits, period_seconds, _restriction_seconds = limit
            current_hits, _state_period_seconds, active_seconds = state
            if active_seconds > 0:
                delays.append(active_seconds)
                continue
            if max_hits <= 0 or period_seconds <= 0:
                continue
            remaining = max_hits - current_hits
            if remaining <= RATE_LIMIT_REMAINING_HEADROOM:
                delays.append(period_seconds)
            else:
                delays.append(MIN_LIMITED_REQUEST_INTERVAL_SECONDS)

    delay = max(delays or [0.0])
    if delay <= 0:
        return 0.0
    return delay + RATE_LIMIT_SAFETY_SECONDS


def trade2_background_pacing_delay(headers: Any) -> float:
    """Return a smooth interval that stays below each advertised window capacity."""
    delays = [BACKGROUND_DEFAULT_INTERVAL_SECONDS]
    rules = _split_header_list(_get_header(headers, "X-Rate-Limit-Rules"))
    for rule in rules:
        limits = _split_header_list(_get_header(headers, f"X-Rate-Limit-{rule}"))
        states = _split_header_list(_get_header(headers, f"X-Rate-Limit-{rule}-State"))
        for limit_text, state_text in zip(limits, states):
            limit = _parse_rate_triplet(limit_text)
            state = _parse_rate_triplet(state_text)
            if not limit or not state:
                continue
            max_hits, period_seconds, _restriction_seconds = limit
            if not math.isfinite(max_hits) or not math.isfinite(period_seconds) or max_hits <= 0 or period_seconds <= 0:
                continue
            current_hits = max(0.0, state[0])
            capacity_interval = period_seconds / (max_hits * BACKGROUND_WINDOW_CAPACITY)
            occupancy_factor = max(1.0, current_hits / (max_hits * BACKGROUND_WINDOW_CAPACITY))
            delays.append(capacity_interval * occupancy_factor)
    return max(delays)


def reset_trade2_rate_limit_state() -> None:
    global _trade2_background_next_request_ts, _trade2_background_interval_seconds, _trade2_background_started
    _trade2_next_request_ts_by_route.clear()
    _trade2_background_intervals.clear()
    _trade2_background_next_request_ts = 0.0
    _trade2_background_interval_seconds = BACKGROUND_DEFAULT_INTERVAL_SECONDS
    _trade2_background_started = False


def _trade2_lock() -> asyncio.Lock:
    global _trade2_request_lock, _trade2_request_lock_loop
    loop = asyncio.get_running_loop()
    if _trade2_request_lock is None or _trade2_request_lock_loop is not loop:
        _trade2_request_lock = asyncio.Lock()
        _trade2_request_lock_loop = loop
    return _trade2_request_lock


def _route_key(value: str | Callable[[], str] | None) -> str:
    if callable(value):
        try:
            value = value()
        except Exception:
            value = None
    return str(value or "default").strip() or "default"


async def trade2_rate_limited_request(
    request: Callable[[], Awaitable[Any]],
    *,
    route_key: str | Callable[[], str] | None = None,
    background: bool = False,
    pacing_group: str = "default",
) -> Any:
    global _trade2_background_next_request_ts, _trade2_background_interval_seconds, _trade2_background_started
    while True:
        async with _trade2_lock():
            now = time.time()
            key = _route_key(route_key)
            hard_wait = _trade2_next_request_ts_by_route.get(key, 0.0) - now
            if hard_wait > 0 and MAX_RATE_LIMIT_WAIT_SECONDS > 0 and hard_wait > MAX_RATE_LIMIT_WAIT_SECONDS:
                raise Trade2RateLimitWaitError(f"trade2 rate limited; retry after {math.ceil(hard_wait)}s")
            soft_wait = 0.0
            if background:
                if not _trade2_background_started:
                    _trade2_background_started = True
                    _trade2_background_next_request_ts = now + BACKGROUND_INITIAL_DELAY_SECONDS
                soft_wait = _trade2_background_next_request_ts - now
            wait_seconds = max(0.0, hard_wait, soft_wait)
            if wait_seconds <= 0:
                if background:
                    # Резервируем интервал и для неудачной попытки.
                    _trade2_background_next_request_ts = now + _trade2_background_interval_seconds
                try:
                    response = await request()
                except BaseException:
                    if background:
                        _trade2_background_next_request_ts = max(
                            _trade2_background_next_request_ts,
                            time.time() + _trade2_background_interval_seconds,
                        )
                    raise
                delay = trade2_rate_limit_delay(getattr(response, "headers", None))
                if delay > 0:
                    key = _route_key(route_key)
                    _trade2_next_request_ts_by_route[key] = max(
                        _trade2_next_request_ts_by_route.get(key, 0.0),
                        time.time() + delay,
                    )
                if background:
                    headers = getattr(response, "headers", None)
                    if _get_header(headers, "X-Rate-Limit-Rules"):
                        _trade2_background_intervals[pacing_group] = trade2_background_pacing_delay(headers)
                    _trade2_background_interval_seconds = max(
                        _trade2_background_intervals.values(), default=BACKGROUND_DEFAULT_INTERVAL_SECONDS
                    )
                    _trade2_background_next_request_ts = max(
                        _trade2_background_next_request_ts,
                        time.time() + _trade2_background_interval_seconds,
                    )
                return response
        # Оба ожидания освобождают lock. Только лимит сервера приостанавливает очередь в SQLite.
        await asyncio.sleep(wait_seconds)
