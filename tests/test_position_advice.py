from datetime import date, timedelta

from app.position_advice import decide


def _history(start, values, *, volume=100):
    return [
        {
            "timestamp": (start + timedelta(days=index)).isoformat(),
            "rate": rate,
            "volumePrimaryValue": volume,
        }
        for index, rate in enumerate(values)
    ]


def _histories(*, divine=None, chaos=None):
    first = date(2026, 1, 1)
    values = list(range(15))
    return {
        "divine": _history(first, divine or [2.0] * 15),
        "chaos": _history(first, chaos or [1.0] * 15),
    }


def test_chaos_buy_uses_completed_data_and_prior_turnover_cap():
    chaos = [1.0 + 0.03 * day for day in range(15)]
    histories = _histories(chaos=chaos)
    # Deliberately extreme same-day/future values must not affect advice for Jan 16.
    histories["chaos"].append({"timestamp": "2026-01-16", "rate": 99, "volumePrimaryValue": 1e9})

    result = decide(histories, "2026-01-01", "2026-01-16", 1000, 0)

    assert result["asset"] == "chaos"
    assert result["reason"] == "position_sized"
    assert result["phase"] == "middle"
    assert result["known_rate"] == chaos[-1]
    assert 0 < result["allocation"] <= 0.07
    assert result["max_units"] == 49


def test_spread_blocks_small_edge():
    chaos = [1.0 + 0.0005 * day for day in range(15)]
    result = decide(_histories(chaos=chaos), "2026-01-01", "2026-01-16", 1000, 1)

    assert result["asset"] == "exalted"
    assert result["reason"] == "spread_exceeds_edge"
    assert result["allocation"] == 0
    assert result["max_units"] == 0


def test_adverse_held_asset_exits_to_cash():
    divine = [2.0 - 0.04 * day for day in range(15)]
    result = decide(
        _histories(divine=divine), "2026-01-01", "2026-01-16", 1000, 0.5,
        holding="divine",
    )

    assert result["asset"] == "exalted"
    assert result["reason"] == "exit_to_cash"
    assert result["known_rate"] == divine[-1]
    assert result["max_units"] == 0


def test_good_held_asset_is_left_unchanged_when_no_switch_edge():
    divine = [2.0 + 0.02 * day for day in range(15)]
    chaos = [1.0 - 0.005 * day for day in range(15)]
    result = decide(
        _histories(divine=divine, chaos=chaos), "2026-01-01", "2026-01-16", 1000, 0.5,
        holding="divine",
    )

    assert result["asset"] == "divine"
    assert result["reason"] == "hold_current"
    assert result["allocation"] == 0
    assert result["max_units"] == 0


def test_missing_or_stale_held_history_never_becomes_a_sell():
    histories = _histories()
    histories["divine"] = histories["divine"][:11]
    result = decide(histories, "2026-01-01", "2026-01-16", 1000, 0, holding="divine")

    assert result["asset"] == "divine"
    assert result["reason"] == "stale_history"
    assert result["allocation"] == 0
    assert result["max_units"] == 0


def test_missing_chaos_history_while_holding_divine_is_non_executable():
    divine = [2.0 + 0.02 * day for day in range(15)]
    histories = _histories(divine=divine)
    histories.pop("chaos")

    result = decide(histories, "2026-01-01", "2026-01-16", 1000, 0, holding="divine")

    assert result["asset"] == "divine"
    assert result["reason"] == "hold_current"
    # Missing alternate-market history must not turn a hold into a sell.
    assert result["known_rate"] == divine[-1]


def test_zero_latest_volume_freezes_an_adverse_held_position():
    divine = [2.0 - 0.04 * day for day in range(15)]
    histories = _histories(divine=divine)
    histories["divine"][-1]["volumePrimaryValue"] = 0

    result = decide(histories, "2026-01-01", "2026-01-16", 1000, 0, holding="divine")

    assert result["asset"] == "divine"
    assert result["reason"] == "insufficient_history"
    assert result["max_units"] == 0


def test_blocked_never_recommends_trade():
    result = decide({}, "2026-01-01", "2026-01-16", 1000, 0, holding="chaos", blocked=True)

    assert result["asset"] == "chaos"
    assert result["reason"] == "blocked"
    assert result["allocation"] == 0
    assert result["max_units"] == 0
