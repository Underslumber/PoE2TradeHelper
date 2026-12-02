from __future__ import annotations

import asyncio
import json
import logging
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
_trade2_route_deadline_details: dict[str, dict[str, Any]] = {}
_trade2_background_next_request_ts = 0.0
_trade2_background_interval_seconds = BACKGROUND_DEFAULT_INTERVAL_SECONDS
_trade2_background_intervals: dict[str, float] = {}
_trade2_background_started = False
logger = logging.getLogger(__name__)


class Trade2RateLimitWaitError(RuntimeError):
    pass


class Trade2PacingWaitError(Trade2RateLimitWaitError):
    """A local planned wait; it does not indicate an HTTP 429 response."""

    def __init__(self, retry_after: float, reason: str = "last_available_slot_pacing") -> None:
        self.retry_after = max(0, math.ceil(retry_after))
        self.reason = reason
        self.http_429_count = 0
        super().__init__(f"trade2 pacing; retry after {self.retry_after}s; reason={reason}; http_429_count=0")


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


def _window_pacing_delay(limit: tuple[float, float, float], state: tuple[float, float, float]) -> float:
    max_hits, period_seconds, _restriction_seconds = limit
    if max_hits <= 0 or period_seconds <= 0:
        return 0.0
    current_hits = max(0.0, state[0])
    if current_hits == 0:
        return BACKGROUND_DEFAULT_INTERVAL_SECONDS
    capacity_interval = period_seconds / (max_hits * BACKGROUND_WINDOW_CAPACITY)
    occupancy_factor = max(1.0, current_hits / (max_hits * BACKGROUND_WINDOW_CAPACITY))
    return min(period_seconds, capacity_interval * occupancy_factor)


def _rate_limit_decision(
    headers: Any,
    *,
    status_code: int | None,
) -> tuple[float, float, dict[str, Any]]:
    retry_after = _parse_retry_after_seconds(_get_header(headers, "Retry-After"))
    windows: list[dict[str, float | str]] = []
    candidates: list[tuple[float, str]] = []
    pacing_delays: list[tuple[float, str]] = []
    for rule in _split_header_list(_get_header(headers, "X-Rate-Limit-Rules")):
        limits = _split_header_list(_get_header(headers, f"X-Rate-Limit-{rule}"))
        states = _split_header_list(_get_header(headers, f"X-Rate-Limit-{rule}-State"))
        for limit_text, state_text in zip(limits, states):
            limit = _parse_rate_triplet(limit_text)
            state = _parse_rate_triplet(state_text)
            if limit is None or state is None or not all(math.isfinite(part) for part in (*limit, *state)):
                continue
            windows.append(
                {
                    "rule": rule,
                    "max_hits": limit[0],
                    "period_seconds": limit[1],
                    "restriction_seconds": limit[2],
                    "hits": state[0],
                    "state_period_seconds": state[1],
                    "active_seconds": state[2],
                }
            )
            max_hits, period_seconds, _restriction_seconds = limit
            hits, _state_period, active_seconds = state
            if active_seconds > 0:
                candidates.append((active_seconds, "active_restriction"))
            elif max_hits > 0 and period_seconds > 0:
                remaining = max_hits - hits
                if remaining <= 0:
                    candidates.append((period_seconds, "quota_exhausted_no_release_history"))
                elif remaining == 1:
                    pacing_delays.append((_window_pacing_delay(limit, state), "last_available_slot_pacing"))
                else:
                    pacing_delays.append((MIN_LIMITED_REQUEST_INTERVAL_SECONDS, "rate_window_pacing"))
    if retry_after:
        candidates.append((retry_after, "retry_after_header"))

    if status_code == 429:
        confirmed = [(delay, reason) for delay, reason in candidates if reason in {"retry_after_header", "active_restriction"}]
        if confirmed:
            delay, hard_reason = max(confirmed)
            pacing_delay = 0.0
        else:
            exhausted_period = max(
                (delay for delay, reason in candidates if reason == "quota_exhausted_no_release_history"),
                default=0.0,
            )
            delay = max(60.0, exhausted_period)
            hard_reason = "http_429_safe_fallback" if delay == 60.0 else "http_429_exhausted_window_fallback"
            pacing_delay = 0.0
        pacing_reason = "no_local_pacing"
    else:
        if candidates:
            delay, hard_reason = max(candidates)
        else:
            delay = 0.0
            hard_reason = "no_server_wait"
        if pacing_delays:
            pacing_delay, pacing_reason = max(pacing_delays)
        else:
            pacing_delay = 0.0
            pacing_reason = "no_local_pacing"

    details = {
        "status": status_code,
        "http_429_count": int(status_code == 429),
        "retry_after_seconds": retry_after,
        "windows": windows,
        "reason": hard_reason if delay >= pacing_delay else pacing_reason,
        "hard_reason": hard_reason,
        "pacing_reason": pacing_reason,
    }
    if delay > 0:
        delay += RATE_LIMIT_SAFETY_SECONDS
    if pacing_delay > 0:
        pacing_delay += RATE_LIMIT_SAFETY_SECONDS
    return delay, pacing_delay, details


def trade2_rate_limit_delay(headers: Any, *, status_code: int | None = None) -> float:
    """Return the hard server or exhausted-window delay, with a numeric reason available for logs."""
    hard_delay, pacing_delay, _details = _rate_limit_decision(headers, status_code=status_code)
    return max(hard_delay, pacing_delay)


def _log_long_rate_limit_wait(details: dict[str, Any], wait_seconds: float, *, kind: str) -> None:
    logger.warning(
        "trade2 limiter wait: kind=%s wait_seconds=%.1f details=%s",
        kind,
        wait_seconds,
        json.dumps(details, ensure_ascii=False, separators=(",", ":")),
    )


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
            if all(math.isfinite(value) for value in (*limit, *state)):
                delays.append(_window_pacing_delay(limit, state))
    return max(delays)


def reset_trade2_rate_limit_state() -> None:
    global _trade2_background_next_request_ts, _trade2_background_interval_seconds, _trade2_background_started
    _trade2_next_request_ts_by_route.clear()
    _trade2_route_deadline_details.clear()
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
            route_wait = _trade2_next_request_ts_by_route.get(key, 0.0) - now
            deadline_details = _trade2_route_deadline_details.get(key, {})
            if route_wait > 0 and MAX_RATE_LIMIT_WAIT_SECONDS > 0 and route_wait > MAX_RATE_LIMIT_WAIT_SECONDS:
                reason = deadline_details.get("reason", "unknown_saved_deadline")
                if reason == "last_available_slot_pacing":
                    raise Trade2PacingWaitError(route_wait, reason)
                raise Trade2RateLimitWaitError(f"trade2 rate limited; retry after {math.ceil(route_wait)}s")
            soft_wait = 0.0
            if background:
                if not _trade2_background_started:
                    _trade2_background_started = True
                    _trade2_background_next_request_ts = now + BACKGROUND_INITIAL_DELAY_SECONDS
                soft_wait = _trade2_background_next_request_ts - now
            wait_seconds = max(0.0, route_wait, soft_wait)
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
                headers = getattr(response, "headers", None)
                status_code = getattr(response, "status_code", None)
                hard_delay, route_pacing_delay, details = _rate_limit_decision(headers, status_code=status_code)
                response_key = _route_key(route_key)
                if hard_delay > 0 or route_pacing_delay > 0:
                    now = time.time()
                    previous_deadline = _trade2_next_request_ts_by_route.get(response_key, 0.0)
                    hard_deadline = now + hard_delay if hard_delay > 0 else 0.0
                    pacing_deadline = now + route_pacing_delay if route_pacing_delay > 0 else 0.0
                    candidate_deadline = max(hard_deadline, pacing_deadline)
                    next_deadline = max(previous_deadline, candidate_deadline)
                    _trade2_next_request_ts_by_route[response_key] = next_deadline
                    if candidate_deadline > previous_deadline and next_deadline - now > MAX_RATE_LIMIT_WAIT_SECONDS:
                        if pacing_deadline >= hard_deadline:
                            reason = details["pacing_reason"]
                            kind = reason
                        else:
                            reason = details["hard_reason"]
                            kind = reason
                        deadline_details = dict(details)
                        deadline_details["reason"] = reason
                        _trade2_route_deadline_details[response_key] = deadline_details
                        _log_long_rate_limit_wait(deadline_details, next_deadline - now, kind=kind)
                    elif candidate_deadline > previous_deadline:
                        reason = details["pacing_reason"] if pacing_deadline >= hard_deadline else details["hard_reason"]
                        _trade2_route_deadline_details[response_key] = {**details, "reason": reason}
                if background:
                    pacing_interval_updated = False
                    if _get_header(headers, "X-Rate-Limit-Rules"):
                        observed_interval = trade2_background_pacing_delay(headers)
                        previous_group_interval = _trade2_background_intervals.get(
                            pacing_group, BACKGROUND_DEFAULT_INTERVAL_SECONDS
                        )
                        pacing_interval_updated = observed_interval > previous_group_interval
                        _trade2_background_intervals[pacing_group] = observed_interval
                    _trade2_background_interval_seconds = max(
                        _trade2_background_intervals.values(), default=BACKGROUND_DEFAULT_INTERVAL_SECONDS
                    )
                    slowest_group = max(
                        _trade2_background_intervals,
                        key=_trade2_background_intervals.get,
                        default=None,
                    )
                    previous_pacing_deadline = _trade2_background_next_request_ts
                    _trade2_background_next_request_ts = max(
                        _trade2_background_next_request_ts,
                        time.time() + _trade2_background_interval_seconds,
                    )
                    if (
                        _trade2_background_next_request_ts > previous_pacing_deadline
                        and _trade2_background_next_request_ts - time.time() > MAX_RATE_LIMIT_WAIT_SECONDS
                        and _trade2_background_interval_seconds > max(hard_delay, route_pacing_delay)
                        and pacing_interval_updated
                        and slowest_group == pacing_group
                    ):
                        pacing_details = dict(details)
                        pacing_details["reason"] = "local_window_capacity_pacing"
                        _log_long_rate_limit_wait(
                            pacing_details,
                            _trade2_background_next_request_ts - time.time(),
                            kind="local_window_capacity_pacing",
                        )
                return response
        # Оба ожидания освобождают lock. Только лимит сервера приостанавливает очередь в SQLite.
        await asyncio.sleep(wait_seconds)
