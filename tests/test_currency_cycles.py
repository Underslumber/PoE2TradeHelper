from __future__ import annotations

import asyncio

from app.currency_cycles import (
    MAX_CYCLE_TARGETS,
    best_exchange_edge,
    find_currency_cycles_from_edges,
    load_currency_cycles,
    normalize_cycle_targets,
)
from app.trade.cache import SQLiteCacheManager


def _edge(source: str, target: str, rate: float) -> dict:
    return {
        "from": source,
        "to": target,
        "rate": rate,
        "raw_rate": rate,
        "effective_rate": rate,
        "available_from": 10,
        "available_to": 10 * rate,
        "offer_count": 3,
    }


def test_currency_cycles_find_profitable_multi_hop_route() -> None:
    cycles = find_currency_cycles_from_edges(
        [
            _edge("exalted", "divine", 0.01),
            _edge("divine", "chaos", 100),
            _edge("chaos", "exalted", 1.2),
        ],
        base="exalted",
        max_steps=4,
        min_margin=0.01,
    )

    assert cycles[0]["route"] == ["exalted", "divine", "chaos", "exalted"]
    assert cycles[0]["step_count"] == 3
    assert round(cycles[0]["finish_amount"], 4) == 1.2
    assert cycles[0]["severity"] == "signal"


def test_currency_cycles_respect_fee_adjusted_margin() -> None:
    cycles = find_currency_cycles_from_edges(
        [
            {"from": "exalted", "to": "divine", "effective_rate": 0.01 * 0.99},
            {"from": "divine", "to": "exalted", "effective_rate": 101 * 0.99},
        ],
        base="exalted",
        max_steps=2,
        min_margin=0.001,
    )

    assert cycles == []


def test_best_exchange_edge_prefers_liquid_offer_over_tiny_best_price() -> None:
    edge = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {
                    "have_currency": "exalted",
                    "want_currency": "divine",
                    "ratio": 0.011,
                    "stock": 0.1,
                    "have_amount": 90,
                    "want_amount": 1,
                },
                {
                    "have_currency": "exalted",
                    "want_currency": "divine",
                    "ratio": 0.01,
                    "stock": 5,
                    "have_amount": 100,
                    "want_amount": 1,
                },
            ],
        },
        have="exalted",
        want="divine",
        fee_pct=0,
        min_volume=50,
    )

    assert edge is not None
    assert edge["rate"] == 0.01
    assert edge["offer_count"] == 2
    assert edge["available_from"] == 500


def test_best_exchange_edge_skips_zero_stock_offer() -> None:
    edge = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {
                    "have_currency": "exalted",
                    "want_currency": "divine",
                    "ratio": 0.02,
                    "stock": 0,
                    "have_amount": 50,
                    "want_amount": 1,
                },
                {
                    "have_currency": "exalted",
                    "want_currency": "divine",
                    "ratio": 0.01,
                    "stock": 4,
                    "have_amount": 100,
                    "want_amount": 1,
                },
            ],
        },
        have="exalted",
        want="divine",
        fee_pct=0,
        min_volume=10,
    )

    assert edge is not None
    assert edge["rate"] == 0.01
    assert edge["offer_count"] == 1


def test_best_exchange_edge_flags_price_outlier_against_second_offer() -> None:
    edge = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {
                    "have_currency": "exalted",
                    "want_currency": "divine",
                    "ratio": 0.015,
                    "stock": 5,
                    "have_amount": 100,
                    "want_amount": 1.5,
                },
                {
                    "have_currency": "exalted",
                    "want_currency": "divine",
                    "ratio": 0.01,
                    "stock": 5,
                    "have_amount": 100,
                    "want_amount": 1,
                },
            ],
        },
        have="exalted",
        want="divine",
        fee_pct=0.003,
        min_volume=10,
    )

    assert edge is not None
    assert edge["price_outlier"] is True
    assert round(edge["second_best_raw_rate"], 4) == 0.01


def test_currency_cycles_rejects_infeasible_min_lot_as_non_executable() -> None:
    cycles = find_currency_cycles_from_edges(
        [
            {
                "from": "exalted",
                "to": "divine",
                "rate": 0.01,
                "raw_rate": 0.01,
                "effective_rate": 0.01,
                "available_from": 100.0,
                "min_trade_from": 100.0,
                "offer_count": 4,
            },
            {
                "from": "divine",
                "to": "exalted",
                "rate": 110.0,
                "raw_rate": 110.0,
                "effective_rate": 110.0,
                "available_from": 5.0,
                "min_trade_from": 2.0,
                "offer_count": 4,
            },
        ],
        base="exalted",
        max_steps=2,
        min_margin=0.01,
    )

    assert len(cycles) == 1
    cycle = cycles[0]
    assert cycle["executable"] is False
    assert "below_min_lot" in cycle["risk_flags"]
    assert cycle["severity"] == "watch"
    assert round(cycle["min_start_amount"], 2) == 200.0
    assert round(cycle["max_start_amount"], 2) == 100.0


def test_currency_cycles_computes_unit_consistent_base_capacity_and_sample_steps() -> None:
    cycles = find_currency_cycles_from_edges(
        [
            {
                "from": "exalted",
                "to": "divine",
                "rate": 0.01,
                "raw_rate": 0.01,
                "effective_rate": 0.01,
                "available_from": 500.0,
                "min_trade_from": 100.0,
                "offer_count": 5,
            },
            {
                "from": "divine",
                "to": "chaos",
                "rate": 20.0,
                "raw_rate": 20.0,
                "effective_rate": 20.0,
                "available_from": 4.0,
                "min_trade_from": 1.0,
                "offer_count": 5,
            },
            {
                "from": "chaos",
                "to": "exalted",
                "rate": 5.5,
                "raw_rate": 5.5,
                "effective_rate": 5.5,
                "available_from": 200.0,
                "min_trade_from": 20.0,
                "offer_count": 5,
            },
        ],
        base="exalted",
        max_steps=3,
        min_margin=0.01,
    )

    assert len(cycles) == 1
    cycle = cycles[0]
    # Bottleneck: step 1 allows 500 ex, step 2 allows 4 div = 400 ex, step 3 allows 200 chaos = 1000 ex -> 400 ex.
    assert cycle["executable"] is True
    assert round(cycle["max_start_amount"], 2) == 400.0
    assert round(cycle["min_start_amount"], 2) == 100.0
    assert round(cycle["max_profit"], 2) == 40.0
    assert round(cycle["steps"][0]["sample_amount_in"], 2) == 400.0
    assert round(cycle["steps"][0]["sample_amount_out"], 2) == 4.0
    assert round(cycle["steps"][1]["sample_amount_out"], 2) == 80.0
    assert round(cycle["steps"][2]["sample_amount_out"], 2) == 440.0


def test_load_currency_cycles_reuses_edge_cache_and_returns_near_cycles(monkeypatch) -> None:
    memory_cache: dict[str, dict] = {}
    monkeypatch.setattr(SQLiteCacheManager, "get", staticmethod(lambda key: memory_cache.get(key)))
    monkeypatch.setattr(SQLiteCacheManager, "set", staticmethod(lambda key, val, ttl: memory_cache.__setitem__(key, val)))

    calls = {"count": 0}

    async def fake_fetcher(*, league: str, have: str, want: list[str], status: str):
        calls["count"] += 1
        rows = []
        if have == "exalted":
            rows.append({"have_currency": "exalted", "want_currency": "divine", "ratio": 0.01, "stock": 5, "have_amount": 100, "want_amount": 1})
            rows.append({"have_currency": "exalted", "want_currency": "divine", "ratio": 0.0099, "stock": 5, "have_amount": 101, "want_amount": 1})
        elif have == "divine":
            rows.append({"have_currency": "divine", "want_currency": "exalted", "ratio": 99.5, "stock": 500, "have_amount": 1, "want_amount": 99.5})
            rows.append({"have_currency": "divine", "want_currency": "exalted", "ratio": 99.0, "stock": 500, "have_amount": 1, "want_amount": 99.0})
        return {"total": len(rows), "rows": rows}

    first = asyncio.run(
        load_currency_cycles(
            league="TestLeague",
            base="exalted",
            targets=["exalted", "divine"],
            max_steps=2,
            fee_pct=0.003,
            fetcher=fake_fetcher,
            use_cache=True,
        )
    )
    assert calls["count"] == 2
    assert first["cached"] is False
    assert first["cycles"] == []
    assert len(first["near_cycles"]) == 1
    assert first["near_cycles"][0]["margin"] < 0
    assert len(first["edges"]) == 2

    # Changing fee_pct or base reuses cached edges with zero new fetcher calls.
    second = asyncio.run(
        load_currency_cycles(
            league="TestLeague",
            base="divine",
            targets=["exalted", "divine"],
            max_steps=2,
            fee_pct=0.0,
            fetcher=fake_fetcher,
            use_cache=True,
        )
    )
    assert calls["count"] == 2
    assert second["cached"] is True
    assert second["base"] == "divine"

    # Explicit force_refresh refetches.
    third = asyncio.run(
        load_currency_cycles(
            league="TestLeague",
            base="exalted",
            targets=["exalted", "divine"],
            max_steps=2,
            fee_pct=0.003,
            fetcher=fake_fetcher,
            use_cache=True,
            force_refresh=True,
        )
    )
    assert calls["count"] == 4
    assert third["cached"] is False


def test_load_currency_cycles_caps_targets_and_surfaces_rate_limit_retry_after() -> None:
    targets = normalize_cycle_targets("exalted", [f"cur-{i}" for i in range(15)])
    assert len(targets) == MAX_CYCLE_TARGETS

    calls = {"count": 0}

    async def rate_limited_fetcher(*, league: str, have: str, want: list[str], status: str):
        calls["count"] += 1
        raise RuntimeError("HTTP 429 Too Many Requests; Retry-After: 45")

    payload = asyncio.run(
        load_currency_cycles(
            league="TestLeague",
            base="exalted",
            targets=["exalted", "divine", "chaos"],
            fetcher=rate_limited_fetcher,
            use_cache=False,
        )
    )
    # Must stop hitting trade2 after first 429 with long Retry-After.
    assert calls["count"] == 1
    assert payload["rate_limited"] is True
    assert payload["retry_after"] == 45.0
    assert payload["failed_pairs"] == 6
    assert all("want" in err for err in payload["errors"])


def test_currency_cycles_rejects_discrete_lot_mismatch_as_non_executable() -> None:
    edge_ab = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {"have_currency": "a", "want_currency": "b", "ratio": 3 / 4, "stock": 3, "have_amount": 4, "want_amount": 3, "online": True},
                {"have_currency": "a", "want_currency": "b", "ratio": 3 / 4, "stock": 3, "have_amount": 4, "want_amount": 3, "online": True},
            ],
        },
        have="a",
        want="b",
        fee_pct=0.0,
        min_volume=1.0,
    )
    edge_ba = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {"have_currency": "b", "want_currency": "a", "ratio": 3 / 2, "stock": 12, "have_amount": 2, "want_amount": 3, "online": True},
                {"have_currency": "b", "want_currency": "a", "ratio": 3 / 2, "stock": 12, "have_amount": 2, "want_amount": 3, "online": True},
            ],
        },
        have="b",
        want="a",
        fee_pct=0.0,
        min_volume=1.0,
    )
    assert edge_ab is not None and edge_ba is not None

    cycles = find_currency_cycles_from_edges([edge_ab, edge_ba], base="a", max_steps=2, min_margin=0.01)
    assert len(cycles) == 1
    cycle = cycles[0]
    assert cycle["executable"] is False
    assert "lot_mismatch" in cycle["risk_flags"]
    assert cycle["severity"] == "watch"
    assert round(cycle["sample_start_amount"], 2) == 4.0
    assert round(cycle["sample_finish_amount"], 2) == 3.0
    assert round(cycle["sample_profit"], 2) == -1.0
    assert cycle["leftovers"] == [{"currency": "b", "amount": 1.0}]


def test_currency_cycles_flags_unknown_stock_and_offline_offers_as_non_executable() -> None:
    unknown_stock_edge = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {"have_currency": "exalted", "want_currency": "divine", "ratio": 0.01, "stock": None, "have_amount": 100, "want_amount": 1, "online": True},
                {"have_currency": "exalted", "want_currency": "divine", "ratio": 0.01, "stock": None, "have_amount": 100, "want_amount": 1, "online": True},
            ],
        },
        have="exalted",
        want="divine",
        fee_pct=0.0,
        min_volume=1.0,
    )
    offline_edge = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {"have_currency": "divine", "want_currency": "exalted", "ratio": 110.0, "stock": 500, "have_amount": 1, "want_amount": 110, "online": False},
                {"have_currency": "divine", "want_currency": "exalted", "ratio": 110.0, "stock": 500, "have_amount": 1, "want_amount": 110, "online": False},
            ],
        },
        have="divine",
        want="exalted",
        fee_pct=0.0,
        min_volume=1.0,
    )
    assert unknown_stock_edge is not None and offline_edge is not None

    cycles = find_currency_cycles_from_edges([unknown_stock_edge, offline_edge], base="exalted", max_steps=2, min_margin=0.01)
    assert len(cycles) == 1
    assert cycles[0]["executable"] is False
    assert "unknown_stock" in cycles[0]["risk_flags"]
    assert "offline_offer" in cycles[0]["risk_flags"]
    assert cycles[0]["severity"] == "watch"


def test_currency_cycles_finds_exact_tight_start_when_first_step_has_large_stock() -> None:
    edge_ab = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {"have_currency": "a", "want_currency": "b", "ratio": 1.0, "stock": 256, "have_amount": 1, "want_amount": 1, "online": True},
                {"have_currency": "a", "want_currency": "b", "ratio": 1.0, "stock": 256, "have_amount": 1, "want_amount": 1, "online": True},
            ],
        },
        have="a",
        want="b",
        fee_pct=0.0,
        min_volume=1.0,
    )
    edge_ba = best_exchange_edge(
        {
            "total": 2,
            "rows": [
                {"have_currency": "b", "want_currency": "a", "ratio": 41 / 40, "stock": 41, "have_amount": 40, "want_amount": 41, "online": True},
                {"have_currency": "b", "want_currency": "a", "ratio": 41 / 40, "stock": 41, "have_amount": 40, "want_amount": 41, "online": True},
            ],
        },
        have="b",
        want="a",
        fee_pct=0.0,
        min_volume=1.0,
    )
    assert edge_ab is not None and edge_ba is not None

    cycles = find_currency_cycles_from_edges([edge_ab, edge_ba], base="a", max_steps=2, min_margin=0.01)
    assert len(cycles) == 1
    cycle = cycles[0]
    assert cycle["executable"] is True
    assert "lot_mismatch" not in cycle["risk_flags"]
    assert round(cycle["sample_start_amount"], 2) == 40.0
    assert round(cycle["sample_finish_amount"], 2) == 41.0
    assert round(cycle["sample_profit"], 2) == 1.0
    assert cycle["leftovers"] == []
