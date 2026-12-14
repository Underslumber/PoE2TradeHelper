from datetime import date, timedelta

from app.currency_signals import _ARCHIVED, _daily_values, _event_activity, _phase


def test_signal_uses_only_finished_utc_days_and_keeps_zero_volume():
    prices, volume = _daily_values({"history": [
        {"timestamp": "2026-12-01T00:00:00Z", "rate": 999, "volumePrimaryValue": 500},
        {"timestamp": "2026-11-30T00:00:00Z", "rate": 411, "volumePrimaryValue": 0},
    ]}, date(2026, 12, 1))
    assert prices == {date(2026, 11, 30): 411}
    assert volume == {date(2026, 11, 30): 0}


def test_ordinary_decline_is_distinct_from_event_liquidity_shock():
    when = date(2026, 9, 4)
    volumes = {when + timedelta(days=i): (100 if i < -7 else 50 if i < 0 else 25)
               for i in range(-14, 8)}
    event = {"date": when.isoformat(), "status": "measured"}
    _event_activity([event], volumes)
    assert event["activity_change_pct"] == -50
    assert event["activity_adjusted_pct"] == 0
    assert event["action_code"] == "watch_only"


def test_phase_uses_only_earlier_leagues_and_observed_exits():
    result = _phase("Forbidden Rites", "divine", "exalted", date(2026, 11, 30))
    assert result["week"] == 13
    assert {x["league"] for x in result["samples"]} == {"Fate of the Vaal", "Runes of Aldur"}
    assert _phase("Fate of the Vaal", "divine", "exalted", date(2025, 12, 20))["samples"] == []


def test_phase_for_conquerors_of_wraeclast_and_archived_leagues():
    assert {"Fate of the Vaal", "Runes of Aldur", "Forbidden Rites"} <= _ARCHIVED
    result = _phase("Conquerors of Wraeclast", "divine", "exalted", date(2026, 12, 13))
    assert result["week"] == 1
    assert {x["league"] for x in result["samples"]} == {
        "Fate of the Vaal",
        "Runes of Aldur",
        "Forbidden Rites",
    }
