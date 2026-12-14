from datetime import date, timedelta

from app.market_event_study import event_study


def _series(start: date, days: int, value_for_day):
    return {start + timedelta(days=offset): value_for_day(offset) for offset in range(days)}


def test_event_study_separates_announcement_from_launch_and_marks_preleague_event_unrelated():
    rows = event_study(
        "Fate of the Vaal",
        "chaos-orb",
        "divine",
        _series(date(2025, 12, 12), 40, lambda _offset: 0.02),
    )

    teaser = next(row for row in rows if row["date"] == "2025-11-27")
    launch = next(row for row in rows if row["date"] == "2025-12-12")
    assert teaser["publication_date"] == "2025-11-27"
    assert teaser["launch_date"] == "2025-12-12"
    assert teaser["status"] == "unrelated"
    assert launch["publication_date"] == "2025-12-04"
    assert launch["launch_date"] == "2025-12-12"


def test_event_study_adjusts_post_return_for_pretrend_and_reports_window_counts():
    event_day = date(2026, 5, 29)
    first_day = event_day - timedelta(days=8)
    points = _series(
        first_day,
        16,
        lambda offset: 100 * (1.01**offset) if offset < 9 else 100 * (1.01**8) * (1.03 ** (offset - 8)),
    )
    rows = event_study("Runes of Aldur", "chaos-orb", "divine", points)
    launch = next(row for row in rows if row["date"] == event_day.isoformat())

    assert launch["status"] == "measured"
    assert launch["pre_observations"] == launch["post_observations"] == 8
    assert launch["pretrend_pct"] == 7.2135
    assert launch["day_change_pct"] == 1.0
    assert launch["day_change_observations"] == 2
    assert launch["change_pct"] == 22.9874
    assert launch["adjusted_pct"] == 14.7126


def test_event_study_censors_missing_days_and_never_signals_from_singletons():
    event_day = date(2026, 5, 29)
    points = _series(event_day - timedelta(days=8), 16, lambda n: 1 + n / 100)
    del points[event_day - timedelta(days=3)]
    rows = event_study("Runes of Aldur", "chaos-orb", "divine", points)
    launch = next(row for row in rows if row["date"] == event_day.isoformat())
    assert launch["status"] == "censored"
    assert launch["adjusted_pct"] is None
    assert launch["pre_observations"] == 7

    singleton = event_study("Runes of Aldur", "chaos-orb", "divine", {event_day: 1.0})
    launch = next(row for row in singleton if row["date"] == event_day.isoformat())
    assert launch["status"] == "pending"
    assert launch["adjusted_pct"] is None
    assert launch["post_observations"] == 1


def test_event_study_marks_future_events_pending_and_identical_item_quote_unrelated():
    future_day = date(2026, 9, 4)
    points = _series(date(2026, 9, 4), 2, lambda _n: 1.0)
    rows = event_study("Forbidden Rites", "chaos-orb", "divine", points)
    launch = next(row for row in rows if row["date"] == future_day.isoformat())
    assert launch["status"] == "pending"
    assert launch["post_observations"] == 2

    same_currency = event_study("Runes of Aldur", "divine", "divine", points)
    assert all(row["status"] == "unrelated" for row in same_currency)


def test_event_rows_are_json_friendly_and_include_external_announcement():
    rows = event_study("Runes of Aldur", "divine", "exalted", {})
    announcement = next(row for row in rows if row["date"] == "2026-08-25")
    assert announcement["source"] == "Gamescom / GGG external announcement"
    assert announcement["channel"]
    assert announcement["source_url"].startswith("https://")
    assert announcement["status"] == "censored"
    assert announcement["date"] == announcement["publication_date"]


def test_event_catalog_uses_utc_and_distinguishes_announcements_deployments_and_overlaps():
    vaal_rows = event_study("Fate of the Vaal", "chaos-orb", "divine", {})
    patch = next(row for row in vaal_rows if row["date"] == "2025-12-18")
    assert patch["event_phase"] == "announced"
    assert patch["launch_date"] is None
    assert "workbenches appear up to 50% more often" in patch["trade_relevance"]

    runes_rows = event_study("Runes of Aldur", "chaos-orb", "divine", {})
    patch = next(row for row in runes_rows if row["date"] == "2026-06-18")
    assert patch["date_timezone"] == "UTC"
    assert patch["event_phase"] == "deployed"
    assert patch["launch_date"] == "2026-06-18"
    assert "Expedition" in patch["title_en"]
    assert patch["overlaps_known_events"] is True
    assert "2026-06-24" in patch["overlapping_event_dates"]
    currency_preview = next(row for row in runes_rows if row["date"] == "2026-06-24")
    assert "new Atziri's Temple currency" in currency_preview["title_en"]
    assert currency_preview["event_phase"] == "announced"

    full_release_date = next(row for row in runes_rows if row["date"] == "2026-08-25")
    assert full_release_date["overlaps_known_events"] is True
    assert "2026-08-27" in full_release_date["overlapping_event_dates"]
    exilecon = next(row for row in runes_rows if row["date"] == "2026-11-06")
    assert exilecon["date_timezone"] == "UTC"

    forbidden_rows = event_study("Forbidden Rites", "chaos-orb", "divine", {})
    ultimatum = next(row for row in forbidden_rows if row["date"] == "2026-09-02")
    assert "two continuations" in ultimatum["title_en"]
    assert "разные Фрагменты Хозяина испытаний" in ultimatum["title_ru"]


def test_event_study_includes_conquerors_of_wraeclast_launch():
    rows = event_study("Conquerors of Wraeclast", "divine", "exalted", {})
    launch = next(row for row in rows if row["date"] == "2026-12-11")
    assert launch["publication_date"] == "2026-11-06"
    assert launch["event_phase"] == "deployed"
    assert "Conquerors of Wraeclast" in launch["title_en"]

