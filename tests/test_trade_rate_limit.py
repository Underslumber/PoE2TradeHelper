from __future__ import annotations

import asyncio

import pytest

import app.trade.rate_limit as rate_limit
from app.trade.rate_limit import trade2_rate_limit_delay
from app.trade.rate_limit import trade2_rate_limited_request
from app.trade.rate_limit import Trade2RateLimitWaitError


def test_trade2_rate_limit_delay_uses_retry_after() -> None:
    assert trade2_rate_limit_delay({"Retry-After": "17"}) >= 17


@pytest.mark.parametrize("value", [" 2.5 ", "2.5", "3"])
def test_retry_after_accepts_positive_finite_seconds(value):
    assert trade2_rate_limit_delay({"Retry-After": value}) >= float(value)


@pytest.mark.parametrize("value", [None, "nan", "inf", "-1", "invalid", "0"])
def test_retry_after_rejects_invalid_seconds(value):
    assert trade2_rate_limit_delay({"Retry-After": value}) == 0


def test_cooldown_sleep_does_not_block_ready_route_and_rechecks_limit(monkeypatch):
    clock = [0.0]
    calls = []
    sleeps = []

    class Response:
        headers = {}

    async def scenario():
        sleeping = asyncio.Event()
        release = asyncio.Event()

        async def sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 1:
                sleeping.set()
                await release.wait()
            clock[0] += seconds

        async def request(name):
            calls.append(name)
            return Response()

        monkeypatch.setattr(rate_limit.asyncio, "sleep", sleep)
        rate_limit._trade2_next_request_ts_by_route["a"] = 2.0
        delayed = asyncio.create_task(trade2_rate_limited_request(lambda: request("a"), route_key="a"))
        try:
            await asyncio.wait_for(sleeping.wait(), 2)
            await asyncio.wait_for(trade2_rate_limited_request(lambda: request("b"), route_key="b"), 2)
            assert calls == ["b"]
            # Ограничение продлилось во время ожидания: его нельзя пропустить.
            rate_limit._trade2_next_request_ts_by_route["a"] = 4.0
            release.set()
            await asyncio.wait_for(delayed, 2)
            assert calls == ["b", "a"]
            assert sleeps == [2.0, 2.0]
        finally:
            release.set()
            if not delayed.done():
                delayed.cancel()
            await asyncio.gather(delayed, return_exceptions=True)

    monkeypatch.setattr(rate_limit.time, "time", lambda: clock[0])
    rate_limit.reset_trade2_rate_limit_state()
    try:
        asyncio.run(scenario())
    finally:
        rate_limit.reset_trade2_rate_limit_state()


def test_http_requests_remain_serialized_across_routes():
    class Response:
        headers = {}

    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        queued = asyncio.Event()
        calls = []

        async def first():
            calls.append("a")
            started.set()
            await release.wait()
            return Response()

        async def second_request():
            calls.append("b")
            return Response()

        async def second():
            queued.set()
            return await trade2_rate_limited_request(second_request, route_key="b")

        a = asyncio.create_task(trade2_rate_limited_request(first, route_key="a"))
        b = None
        try:
            await asyncio.wait_for(started.wait(), 2)
            b = asyncio.create_task(second())
            await asyncio.wait_for(queued.wait(), 2)
            assert calls == ["a"]
            release.set()
            await asyncio.wait_for(asyncio.gather(a, b), 2)
            assert calls == ["a", "b"]
        finally:
            release.set()
            for task in (a, b):
                if task and not task.done():
                    task.cancel()
            await asyncio.gather(*(task for task in (a, b) if task), return_exceptions=True)

    rate_limit.reset_trade2_rate_limit_state()
    try:
        asyncio.run(scenario())
    finally:
        rate_limit.reset_trade2_rate_limit_state()
def test_trade2_rate_limit_delay_accepts_fractional_and_padded_retry_after() -> None:
    assert trade2_rate_limit_delay({"Retry-After": "1.5"}) >= 1.5
    assert trade2_rate_limit_delay({"Retry-After": " 17 "}) >= 17


def test_trade2_rate_limit_delay_ignores_non_numeric_retry_after() -> None:
    assert trade2_rate_limit_delay({"Retry-After": "Wed, 21 Oct 2099 07:28:00 GMT"}) == 0.0


def test_trade2_rate_limit_delay_does_not_treat_one_remaining_slot_as_exhausted() -> None:
    delay = trade2_rate_limit_delay(
        {
            "X-Rate-Limit-Rules": "Ip",
            "X-Rate-Limit-Ip": "20:5:60",
            "X-Rate-Limit-Ip-State": "19:5:0",
        }
    )

    expected_pacing = min(5, 5 / (20 * rate_limit.BACKGROUND_WINDOW_CAPACITY) * max(1, 19 / (20 * rate_limit.BACKGROUND_WINDOW_CAPACITY)))
    assert delay == expected_pacing + rate_limit.RATE_LIMIT_SAFETY_SECONDS


def test_single_available_slot_without_history_allows_one_conservative_attempt() -> None:
    delay = rate_limit.trade2_rate_limit_delay(
        {
            "X-Rate-Limit-Rules": "Ip",
            "X-Rate-Limit-Ip": "1:21600:60",
            "X-Rate-Limit-Ip-State": "0:21600:0",
        }
    )

    assert delay == rate_limit.BACKGROUND_DEFAULT_INTERVAL_SECONDS + rate_limit.RATE_LIMIT_SAFETY_SECONDS


def test_trade2_rate_limit_delay_uses_active_restriction() -> None:
    delay = trade2_rate_limit_delay(
        {
            "X-Rate-Limit-Rules": "client",
            "X-Rate-Limit-Client": "10:5:10",
            "X-Rate-Limit-Client-State": "11:5:10",
        }
    )

    assert delay >= 10


def test_trade2_rate_limit_delay_observes_every_rule_window() -> None:
    delay = trade2_rate_limit_delay(
        {
            "X-Rate-Limit-Rules": "Ip,Account",
            "X-Rate-Limit-Ip": "10:5:60,20:10:60",
            "X-Rate-Limit-Ip-State": "2:5:0,20:10:0",
            "X-Rate-Limit-Account": "1:5:30",
            "X-Rate-Limit-Account-State": "1:5:0",
        }
    )

    assert delay >= 10


def test_429_prefers_explicit_retry_and_active_restriction_over_window_period() -> None:
    headers = {
        "Retry-After": "5",
        "X-Rate-Limit-Rules": "Ip",
        "X-Rate-Limit-Ip": "10:21599:21600",
        "X-Rate-Limit-Ip-State": "10:21599:0",
    }

    assert rate_limit.trade2_rate_limit_delay(headers, status_code=429) == 5 + rate_limit.RATE_LIMIT_SAFETY_SECONDS
    headers["X-Rate-Limit-Ip-State"] = "10:21599:21600"
    assert rate_limit.trade2_rate_limit_delay(headers, status_code=429) == 21600 + rate_limit.RATE_LIMIT_SAFETY_SECONDS


def test_429_without_metadata_keeps_a_safe_wait_for_an_exhausted_window() -> None:
    headers = {
        "X-Rate-Limit-Rules": "Ip",
        "X-Rate-Limit-Ip": "10:21599:21600",
        "X-Rate-Limit-Ip-State": "10:21599:0",
    }

    assert rate_limit.trade2_rate_limit_delay(headers, status_code=429) >= 21599


def test_long_exhausted_window_log_has_numeric_diagnostics_without_request_url(caplog) -> None:
    class FakeResponse:
        status_code = 200
        headers = {
            "X-Rate-Limit-Rules": "Ip",
            "X-Rate-Limit-Ip": "10:21599:21600",
            "X-Rate-Limit-Ip-State": "10:21599:0",
        }

    async def scenario():
        async def request():
            return FakeResponse()

        await trade2_rate_limited_request(request, route_key="proxy-a")

    rate_limit.reset_trade2_rate_limit_state()
    try:
        asyncio.run(scenario())
        message = caplog.text
        assert '"status":200' in message
        assert '"max_hits":10.0' in message
        assert '"hits":10.0' in message
        assert "quota_exhausted_no_release_history" in message
        assert "pathofexile" not in message.lower()
    finally:
        rate_limit.reset_trade2_rate_limit_state()


@pytest.mark.parametrize("background", [False, True])
def test_one_remaining_slot_sets_shared_bounded_route_deadline(background, monkeypatch) -> None:
    clock = [0.0]
    request_times = []

    class FirstResponse:
        status_code = 200
        headers = {
            "X-Rate-Limit-Rules": "Ip",
            "X-Rate-Limit-Ip": "100:21600:60",
            "X-Rate-Limit-Ip-State": "99:21600:0",
        }

    class LaterResponse:
        status_code = 200
        headers = {}

    async def scenario():
        responses = [FirstResponse(), LaterResponse()]

        async def sleep(seconds):
            clock[0] += seconds

        async def request():
            request_times.append(clock[0])
            return responses.pop(0)

        monkeypatch.setattr(rate_limit.asyncio, "sleep", sleep)
        await trade2_rate_limited_request(request, route_key="shared-route", background=background)
        with pytest.raises(rate_limit.Trade2PacingWaitError) as exc_info:
            await trade2_rate_limited_request(request, route_key="shared-route", background=background)
        assert exc_info.value.http_429_count == 0
        assert request_times == ([rate_limit.BACKGROUND_INITIAL_DELAY_SECONDS] if background else [0.0])

        clock[0] = rate_limit._trade2_next_request_ts_by_route["shared-route"]
        await trade2_rate_limited_request(request, route_key="shared-route", background=background)

    monkeypatch.setattr(rate_limit.time, "time", lambda: clock[0])
    rate_limit.reset_trade2_rate_limit_state()
    try:
        asyncio.run(scenario())
        assert len(request_times) == 2
        assert request_times[1] >= request_times[0] + 300
    finally:
        rate_limit.reset_trade2_rate_limit_state()


def test_trade2_rate_limited_request_fails_fast_on_long_wait(monkeypatch) -> None:
    class FakeResponse:
        headers = {"Retry-After": "30"}

    async def fake_request():
        return FakeResponse()

    async def run_check() -> None:
        rate_limit.reset_trade2_rate_limit_state()
        await trade2_rate_limited_request(fake_request)
        with pytest.raises(Trade2RateLimitWaitError, match="retry after"):
            await trade2_rate_limited_request(fake_request)

    monkeypatch.setattr(rate_limit, "MAX_RATE_LIMIT_WAIT_SECONDS", 1.0)
    try:
        asyncio.run(run_check())
    finally:
        rate_limit.reset_trade2_rate_limit_state()


def test_trade2_rate_limited_request_tracks_routes_independently(monkeypatch) -> None:
    class FakeResponse:
        headers = {"Retry-After": "30"}

    async def fake_request():
        return FakeResponse()

    async def run_check() -> None:
        rate_limit.reset_trade2_rate_limit_state()
        await trade2_rate_limited_request(fake_request, route_key="proxy-a")
        await trade2_rate_limited_request(fake_request, route_key="proxy-b")
        with pytest.raises(Trade2RateLimitWaitError, match="retry after"):
            await trade2_rate_limited_request(fake_request, route_key="proxy-a")

    monkeypatch.setattr(rate_limit, "MAX_RATE_LIMIT_WAIT_SECONDS", 1.0)
    try:
        asyncio.run(run_check())
    finally:
        rate_limit.reset_trade2_rate_limit_state()


def test_background_requests_use_bounded_global_pacing_across_proxies(monkeypatch) -> None:
    clock = [0.0]
    request_times = []
    sleeps = []

    class FakeResponse:
        headers = {}

    async def scenario():
        async def sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds

        async def request():
            request_times.append(clock[0])
            return FakeResponse()

        monkeypatch.setattr(rate_limit.asyncio, "sleep", sleep)
        await trade2_rate_limited_request(request, route_key="proxy-a", background=True)
        await trade2_rate_limited_request(request, route_key="proxy-b", background=True)

    monkeypatch.setattr(rate_limit.time, "time", lambda: clock[0])
    rate_limit.reset_trade2_rate_limit_state()
    try:
        asyncio.run(scenario())
        assert request_times == [rate_limit.BACKGROUND_INITIAL_DELAY_SECONDS, 2 * rate_limit.BACKGROUND_DEFAULT_INTERVAL_SECONDS]
        assert sleeps == [rate_limit.BACKGROUND_INITIAL_DELAY_SECONDS, rate_limit.BACKGROUND_DEFAULT_INTERVAL_SECONDS]
        assert max(sleeps) < rate_limit.MAX_RATE_LIMIT_WAIT_SECONDS
    finally:
        rate_limit.reset_trade2_rate_limit_state()


@pytest.mark.parametrize("first_background", [False, True])
def test_hard_route_cooldown_is_shared_by_interactive_and_background(first_background, monkeypatch) -> None:
    calls = []

    class FakeResponse:
        headers = {"Retry-After": "30"}

    async def request():
        calls.append("called")
        return FakeResponse()

    async def run_check():
        rate_limit.reset_trade2_rate_limit_state()
        await trade2_rate_limited_request(request, route_key="shared-route", background=first_background)
        with pytest.raises(Trade2RateLimitWaitError, match="retry after"):
            await trade2_rate_limited_request(request, route_key="shared-route", background=not first_background)

    monkeypatch.setattr(rate_limit, "MAX_RATE_LIMIT_WAIT_SECONDS", 8.0)
    monkeypatch.setattr(rate_limit, "BACKGROUND_INITIAL_DELAY_SECONDS", 0.0)
    monkeypatch.setattr(rate_limit, "BACKGROUND_DEFAULT_INTERVAL_SECONDS", 0.0)
    try:
        asyncio.run(run_check())
        assert calls == ["called"]
    finally:
        rate_limit.reset_trade2_rate_limit_state()


def test_background_slow_window_is_smoothed_without_hard_rate_limit(monkeypatch) -> None:
    clock = [0.0]
    request_times = []
    sleeps = []

    class FirstResponse:
        status_code = 200
        headers = {
            "X-Rate-Limit-Rules": "Ip",
            "X-Rate-Limit-Ip": "10:120:60",
            "X-Rate-Limit-Ip-State": "1:120:0",
        }

    class LaterResponse:
        headers = {}

    async def scenario():
        responses = [FirstResponse(), LaterResponse(), LaterResponse()]

        async def sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds

        async def request():
            request_times.append(clock[0])
            return responses.pop(0)

        monkeypatch.setattr(rate_limit.asyncio, "sleep", sleep)
        for group in ("search", "fetch", "search"):
            await trade2_rate_limited_request(request, route_key="proxy-a", background=True, pacing_group=group)

    monkeypatch.setattr(rate_limit.time, "time", lambda: clock[0])
    monkeypatch.setattr(rate_limit, "MAX_RATE_LIMIT_WAIT_SECONDS", 8.0)
    rate_limit.reset_trade2_rate_limit_state()
    try:
        asyncio.run(scenario())
        assert request_times == [rate_limit.BACKGROUND_INITIAL_DELAY_SECONDS, 16.5, 31.5]
        assert sleeps == [rate_limit.BACKGROUND_INITIAL_DELAY_SECONDS, 15.0, 15.0]
        assert rate_limit._trade2_next_request_ts_by_route["proxy-a"] == 2.1
    finally:
        rate_limit.reset_trade2_rate_limit_state()


def test_background_pacing_advances_after_failed_network_attempt(monkeypatch) -> None:
    clock = [0.0]
    request_times = []
    sleeps = []

    class FakeResponse:
        headers = {}

    async def scenario():
        outcomes = [RuntimeError("network failed"), FakeResponse()]

        async def sleep(seconds):
            sleeps.append(seconds)
            clock[0] += seconds

        async def request():
            request_times.append(clock[0])
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(rate_limit.asyncio, "sleep", sleep)
        with pytest.raises(RuntimeError, match="network failed"):
            await trade2_rate_limited_request(request, route_key="proxy-a", background=True)
        await trade2_rate_limited_request(request, route_key="proxy-b", background=True)

    monkeypatch.setattr(rate_limit.time, "time", lambda: clock[0])
    rate_limit.reset_trade2_rate_limit_state()
    try:
        asyncio.run(scenario())
        assert request_times == [rate_limit.BACKGROUND_INITIAL_DELAY_SECONDS, 2 * rate_limit.BACKGROUND_DEFAULT_INTERVAL_SECONDS]
        assert sleeps == [rate_limit.BACKGROUND_INITIAL_DELAY_SECONDS, rate_limit.BACKGROUND_DEFAULT_INTERVAL_SECONDS]
    finally:
        rate_limit.reset_trade2_rate_limit_state()
