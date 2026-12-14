from __future__ import annotations

import asyncio

from app.web import routes


def test_category_rates_latest_marks_stored_snapshot(monkeypatch) -> None:
    def fake_read_latest_rates(**kwargs):
        return {
            "created_ts": 10.0,
            "league": kwargs["league"],
            "category": kwargs["category"],
            "target": kwargs["target"],
            "status": kwargs["status"],
            "source": "poe.ninja",
            "cached": True,
            "rows": [{"id": "chaos", "median": 2.0}],
        }

    monkeypatch.setattr(routes, "read_latest_rates", fake_read_latest_rates)

    payload = routes.api_trade_category_rates_latest(
        league="Fate",
        category="Currency",
        target="exalted",
        status="any",
    )

    assert payload["stored"] is True
    assert payload["cached"] is True
    assert payload["rows"] == [{"id": "chaos", "median": 2.0}]


def test_category_rates_latest_omits_rows_when_unchanged(monkeypatch) -> None:
    def fake_read_latest_rates(**kwargs):
        return {
            "created_ts": 10.0,
            "league": kwargs["league"],
            "category": kwargs["category"],
            "target": kwargs["target"],
            "status": kwargs["status"],
            "source": "poe.ninja",
            "cached": True,
            "rows": [{"id": "chaos", "median": 2.0}],
        }

    monkeypatch.setattr(routes, "read_latest_rates", fake_read_latest_rates)

    payload = routes.api_trade_category_rates_latest(
        league="Fate",
        category="Currency",
        target="exalted",
        status="any",
        since_ts=10.0,
    )

    assert payload["stored"] is True
    assert payload["unchanged"] is True
    assert "rows" not in payload


def test_category_rates_returns_stored_snapshot_on_live_timeout(monkeypatch) -> None:
    async def slow_get_category_rates(**kwargs):
        await asyncio.sleep(60)

    def fake_read_latest_rates(**kwargs):
        return {
            "created_ts": 10.0,
            "league": kwargs["league"],
            "category": kwargs["category"],
            "target": kwargs["target"],
            "status": kwargs["status"],
            "source": "trade2",
            "rows": [{"id": "incursion-item", "median": 2.0}],
        }

    monkeypatch.setattr(routes, "TRADE_CATEGORY_LIVE_TIMEOUT_SECONDS", 0.001)
    monkeypatch.setattr(routes, "get_category_rates", slow_get_category_rates)
    monkeypatch.setattr(routes, "read_latest_rates", fake_read_latest_rates)

    payload = asyncio.run(
        routes.api_trade_category_rates(
            league="Standard",
            category="Incursion",
            target="exalted",
            status="any",
        )
    )

    assert payload["stored"] is True
    assert payload["cached"] is True
    assert payload["live_refresh_timeout"] is True
    assert payload["rows"] == [{"id": "incursion-item", "median": 2.0}]
    assert payload["errors"][-1]["source"] == "trade2/live-refresh"


def test_category_rates_returns_empty_payload_on_live_timeout_without_snapshot(monkeypatch) -> None:
    async def slow_get_category_rates(**kwargs):
        await asyncio.sleep(60)

    monkeypatch.setattr(routes, "TRADE_CATEGORY_LIVE_TIMEOUT_SECONDS", 0.001)
    monkeypatch.setattr(routes, "get_category_rates", slow_get_category_rates)
    monkeypatch.setattr(routes, "read_latest_rates", lambda **kwargs: None)

    payload = asyncio.run(
        routes.api_trade_category_rates(
            league="Standard",
            category="Incursion",
            target="exalted",
            status="any",
        )
    )

    assert payload["stored"] is False
    assert payload["cached"] is False
    assert payload["live_refresh_timeout"] is True
    assert payload["rows"] == []
    assert payload["errors"][-1]["source"] == "trade2/live-refresh"
    assert "error" not in payload


def test_latest_item_market_falls_back_to_item_history(monkeypatch) -> None:
    def fake_read_latest_rates(**kwargs):
        return {
            "created_ts": 10.0,
            "league": kwargs["league"],
            "category": kwargs["category"],
            "target": kwargs["target"],
            "status": kwargs["status"],
            "source": "trade2/search+fetch:overview",
            "cached": True,
            "rows": [{"id": "base:other", "low": 1.0}],
        }

    def fake_read_item_history(**kwargs):
        assert kwargs["category"] == "ItemBases"
        assert kwargs["item_id"] == "base:waxed-jacket"
        return [
            {"created_ts": 8.0, "value": 0.2, "price": 0.2, "source": "trade2/search+fetch:overview"},
            {"created_ts": 9.0, "value": 0.4, "price": 0.4, "source": "trade2/search+fetch:overview"},
        ]

    monkeypatch.setattr(routes, "read_latest_rates", fake_read_latest_rates)
    monkeypatch.setattr(routes, "read_item_history", fake_read_item_history)

    market = routes._latest_item_market("Fate", "ItemBases", "exalted", "base:waxed-jacket")

    assert market["price"] == 0.4
    assert market["created_ts"] == 9.0
    assert market["sparkline_kind"] == "price"


def test_market_diagnostics_uses_latest_snapshot_and_history(monkeypatch) -> None:
    latest = {
        "created_ts": 3700.0,
        "league": "Fate",
        "category": "Currency",
        "target": "exalted",
        "status": "any",
        "source": "poe.ninja",
        "rows": [{"id": "cheap", "median": 12.0, "change": -9, "volume": 50}],
    }

    def fake_read_latest_rates(**kwargs):
        assert kwargs["league"] == "Fate"
        return latest

    def fake_read_history(**kwargs):
        assert kwargs["limit"] == 24
        return [
            {
                "created_ts": 100.0,
                "league": "Fate",
                "category": "Currency",
                "target": "exalted",
                "status": "any",
                "source": "poe.ninja",
                "rows": [{"id": "cheap", "median": 10.0, "change": -10, "volume": 50}],
            },
            latest,
        ]

    monkeypatch.setattr(routes, "read_latest_rates", fake_read_latest_rates)
    monkeypatch.setattr(routes, "read_history", fake_read_history)

    payload = routes.api_trade_market_diagnostics(
        league="Fate",
        category="Currency",
        target="exalted",
        status="any",
        expected_items=3,
        history_limit=24,
        horizon_hours=1,
    )

    assert payload["schema_version"] == "poe2-market-diagnostics/v1"
    assert payload["stored"] is True
    assert payload["health"]["priced"] == 1
    assert payload["health"]["expected"] == 3
    assert payload["backtest"]["evaluated"] == 1


def test_historical_currency_benchmark_never_uses_future_or_stale_snapshot() -> None:
    base_ts = 1_760_000_000
    cache_key = ("benchmark_history", "Fate", "exalted")
    future = {
        "created_ts": base_ts + 3600,
        "rows": [{"id": "divine", "median": 100}],
    }
    stale = {
        "created_ts": base_ts - 37 * 3600,
        "rows": [{"id": "divine", "median": 100}],
    }

    assert routes._benchmark_price_at("Fate", "exalted", "divine", base_ts, {cache_key: [future]}) is None
    assert routes._benchmark_price_at("Fate", "exalted", "divine", base_ts, {cache_key: [stale]}) is None


def test_historical_currency_benchmark_waits_for_hourly_and_daily_bucket_end() -> None:
    cache_key = ("benchmark_history", "Fate", "exalted")
    hourly = {"created_ts": 3600, "granularity": "hourly", "rows": [{"id": "divine", "median": 100}]}
    daily = {"created_ts": 86400, "granularity": "daily", "rows": [{"id": "divine", "median": 100}]}

    assert routes._benchmark_price_at("Fate", "exalted", "divine", 4000, {cache_key: [hourly]}) is None
    assert routes._benchmark_price_at("Fate", "exalted", "divine", 7200, {cache_key: [hourly]}) == 100
    assert routes._benchmark_price_at("Fate", "exalted", "divine", 90000, {cache_key: [daily]}) is None
    assert routes._benchmark_price_at("Fate", "exalted", "divine", 172800, {cache_key: [daily]}) == 100


def test_item_base_account_market_keeps_row_observation_timestamp(monkeypatch) -> None:
    snapshot = {
        "created_ts": 200,
        "target": "exalted",
        "source": "trade2/search+fetch",
        "rows": [{"id": "base:test", "median": 5, "stored_created_ts": 100}],
    }
    monkeypatch.setattr(routes, "_latest_rates_snapshot", lambda *_args, **_kwargs: snapshot)
    monkeypatch.setattr(routes, "_enrich_itembase_recent_demand", lambda _league, _target, _item, market, _cache: market)

    market = routes._latest_item_market("Fate", "ItemBases", "exalted", "base:test", {})

    assert market["created_ts"] == 200
    assert market["stored_created_ts"] == 100


def test_trade_static_uses_bootstrap_fallback_without_error_field(monkeypatch) -> None:
    async def fake_get_trade_static():
        raise RuntimeError("trade2 unavailable")

    monkeypatch.setattr(routes, "get_trade_static", fake_get_trade_static)

    payload = asyncio.run(routes.api_trade_static())

    assert payload["fallback"] is True
    assert "error" not in payload
    currency_ids = {entry["id"] for entry in payload["categories"]["Currency"]}
    assert {"wisdom", "chance", "vaal", "greater-exalted-orb"} <= currency_ids
    assert payload["categories"]["Runes"]
    assert payload["categories"]["Essences"]
    assert payload["categories"]["Forgemarks"]
    for entries in payload["categories"].values():
        assert all(entry["image"].startswith("https://www.pathofexile.com/gen/image/") for entry in entries)
    assert payload["category_meta"][0]["id"] == "Currency"
    forgemarks_meta = next(item for item in payload["category_meta"] if item["id"] == "Forgemarks")
    assert forgemarks_meta["label_ru"]
    assert "Forgemarks" not in forgemarks_meta["label_ru"]
    assert all(category["icon"] for category in payload["category_meta"])


def test_trade_leagues_uses_bootstrap_fallback_without_error_field(monkeypatch) -> None:
    async def fake_get_trade_leagues():
        raise RuntimeError("trade2 unavailable")

    monkeypatch.setattr(routes, "get_trade_leagues", fake_get_trade_leagues)

    payload = asyncio.run(routes.api_trade_leagues())

    assert payload["fallback"] is True
    assert "error" not in payload
    assert payload["leagues"][0]["id"] == "Conquerors of Wraeclast"
    assert "HC Conquerors of Wraeclast" in {league["id"] for league in payload["leagues"]}


def test_item_base_market_refresh_starts_background_job(monkeypatch) -> None:
    calls = {"start": 0, "get": 0}

    async def noop_job():
        return {}

    def fake_start(**kwargs):
        calls["start"] += 1
        assert kwargs["q"] == "Амулет с янтарём"
        assert kwargs["status"] == "securable"
        assert kwargs["min_ilvl"] == 82
        assert kwargs["sample_limit"] == 100
        return {"status": "queued"}, noop_job()

    async def fake_get(**kwargs):
        calls["get"] += 1
        assert kwargs["force_refresh"] is False
        assert kwargs["status"] == "securable"
        assert kwargs["min_ilvl"] == 82
        assert kwargs["sample_limit"] == 100
        assert kwargs["price_trigger"] == "below"
        assert kwargs["price_value"] == 10
        assert kwargs["price_currency"] == "exalted"
        assert kwargs["hide_weak_activity"] is True
        return {"rows": [], "refresh_job": {"status": "queued"}}

    monkeypatch.setattr(routes, "start_item_base_market_refresh_job", fake_start)
    monkeypatch.setattr(routes, "get_item_base_market", fake_get)

    payload = asyncio.run(
        routes.api_trade_item_base_market(
            league="PoE2 - Test",
            target="exalted",
            status="securable",
            q="Амулет с янтарём",
            limit=40,
            min_ilvl=82,
            price_trigger="below",
            price_value=10,
            price_currency="exalted",
            hide_weak_activity=True,
            sample_limit=100,
            refresh=True,
        )
    )

    assert calls == {"start": 1, "get": 1}
    assert payload["refresh_job"]["status"] == "queued"


def test_item_base_market_blank_refresh_starts_background_scan(monkeypatch) -> None:
    calls = {"start": 0, "get": 0}

    async def noop_job():
        return {}

    def fake_start(**kwargs):
        calls["start"] += 1
        assert kwargs["q"] == ""
        assert kwargs["status"] == "securable"
        assert kwargs["min_ilvl"] == 82
        assert kwargs["sample_limit"] == 100
        return {"status": "queued"}, noop_job()

    async def fake_get(**kwargs):
        calls["get"] += 1
        assert kwargs["force_refresh"] is False
        assert kwargs["q"] == ""
        assert kwargs["min_ilvl"] == 82
        assert kwargs["price_trigger"] == ""
        assert kwargs["price_value"] is None
        assert kwargs["price_currency"] == ""
        return {"rows": [], "refresh_job": {"status": "queued"}}

    monkeypatch.setattr(routes, "start_item_base_market_refresh_job", fake_start)
    monkeypatch.setattr(routes, "get_item_base_market", fake_get)

    payload = asyncio.run(
        routes.api_trade_item_base_market(
            league="PoE2 - Test",
            target="exalted",
            status="securable",
            q="",
            limit=40,
            min_ilvl=82,
            price_trigger="",
            price_value=None,
            price_currency="",
            sample_limit=100,
            refresh=True,
        )
    )

    assert calls == {"start": 1, "get": 1}
    assert payload["refresh_job"]["status"] == "queued"


def test_api_trade_recipes_supports_all_categories_and_reuses_snapshot_recipes(monkeypatch) -> None:
    analyze_calls = {"count": 0}

    def fail_if_recomputed(*args, **kwargs):
        analyze_calls["count"] += 1
        return {"opportunities": [], "set_costs": [], "missing": []}

    def fake_read_latest_rates(**kwargs):
        if kwargs["category"] == "Breach":
            return {
                "created_ts": 1000.0,
                "league": kwargs["league"],
                "category": "Breach",
                "target": kwargs["target"],
                "rows": [],
                "recipes": {
                    "schema_version": "poe2-recipe-analysis/v1",
                    "category": "Breach",
                    "target": kwargs["target"],
                    "opportunities": [{"source": "breach-splinter", "result": "breachstone", "profit": 15, "margin": 0.5}],
                    "set_costs": [],
                    "missing": [],
                },
            }
        return None

    monkeypatch.setattr(routes, "read_latest_rates", fake_read_latest_rates)
    monkeypatch.setattr(routes, "analyze_recipes", fail_if_recomputed)

    single = routes.api_trade_recipes(league="Fate", category="Breach", target="exalted", status="any")
    assert single["stored"] is True
    assert single["opportunities"][0]["result"] == "breachstone"
    assert analyze_calls["count"] == 0

    combined = routes.api_trade_recipes(league="Fate", category="all", target="exalted", status="any")
    assert combined["stored"] is True
    assert combined["category"] == "all"
    assert combined["opportunities"][0]["category"] == "Breach"


def test_api_trade_currency_cycles_forwards_refresh_and_near_limit(monkeypatch) -> None:
    captured = {}

    async def fake_load_currency_cycles(**kwargs):
        captured.update(kwargs)
        return {"cycles": [], "near_cycles": [], "edges": [], "cached": False}

    monkeypatch.setattr(routes, "load_currency_cycles", fake_load_currency_cycles)

    payload = asyncio.run(
        routes.api_trade_currency_cycles(
            league="Fate",
            base="exalted",
            targets="exalted,divine,chaos",
            status="online",
            max_steps=3,
            min_margin=0.001,
            fee_pct=0.004,
            min_volume=1.0,
            limit=30,
            near_limit=5,
            refresh=True,
        )
    )
    assert payload["cached"] is False
    assert captured["force_refresh"] is True
    assert captured["near_limit"] == 5
    assert captured["targets"] == ["exalted", "divine", "chaos"]
