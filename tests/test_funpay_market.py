import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.db.models import Base, FunpayRubOffer
import app.funpay_market as funpay_market
from app.funpay_market import (
    aggregate_funpay_offers,
    build_funpay_calendar_recommendations,
    build_funpay_rub_context,
    funpay_league_key,
    parse_funpay_chips_html,
    save_funpay_rub_snapshot,
)


def test_fetch_funpay_chips_html_requests_rub_currency(monkeypatch):
    captured = {}

    class FakeResponse:
        text = "<html></html>"

        def raise_for_status(self):
            return None

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return None

        async def get(self, url):
            captured["url"] = url
            return FakeResponse()

    def fake_outbound_httpx_client(**kwargs):
        captured.update(kwargs)
        return FakeClient()

    monkeypatch.setattr(funpay_market, "outbound_httpx_client", fake_outbound_httpx_client)

    html = asyncio.run(funpay_market.fetch_funpay_chips_html("https://funpay.com/chips/209/"))

    assert html == "<html></html>"
    assert captured["headers"]["Cookie"] == "cy=rub"
    assert captured["url"] == "https://funpay.com/chips/209/"


def test_parse_funpay_chips_html_extracts_public_offer_rows():
    html = """
    <select name="server"><option value="12280">Fate of the Vaal</option></select>
    <select name="side"><option value="106">Божественные сферы</option></select>
    <div class="tc table-hover showcase-table">
      <a href="https://funpay.com/chips/offer?id=2485611-582-209-12280-106" class="tc-item" data-server="12280" data-side="106" data-online="1">
        <div class="tc-server hidden-xxs">Fate of the Vaal</div>
        <div class="tc-side hidden-xxs">Божественные сферы 🔥</div>
        <div class="media media-user online">
          <div class="avatar-photo" data-href="https://funpay.com/users/2485611/"></div>
          <div class="media-user-name">seller</div>
          <span class="rating-mini-count">1041</span>
        </div>
        <div class="tc-amount" data-s="400">400</div>
        <div class="tc-price"><div>12.5 <span class="unit">₽</span></div></div>
      </a>
    </div>
    """

    parsed = parse_funpay_chips_html(html)

    assert len(parsed["offers"]) == 1
    offer = parsed["offers"][0]
    assert offer["offer_id"] == "2485611-582-209-12280-106"
    assert offer["league"] == "Fate of the Vaal"
    assert offer["currency_name"] == "Божественные сферы 🔥"
    assert offer["trade_item_id"] == "divine"
    assert offer["seller_id"] == "2485611"
    assert offer["seller_name"] == "seller"
    assert offer["seller_reviews"] == 1041
    assert offer["seller_online"] is True
    assert offer["stock"] == 400
    assert offer["rub_per_unit"] == 12.5


def test_save_funpay_rub_snapshot_deduplicates_repeated_offer_ids():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    offer = {
        "offer_id": "2485611-582-209-12280-106",
        "offer_url": "https://funpay.com/chips/offer?id=2485611-582-209-12280-106",
        "league": "Fate of the Vaal",
        "league_id": "12280",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "2485611",
        "seller_name": "seller",
        "seller_reviews": 1041,
        "seller_online": True,
        "stock": 400,
        "rub_per_unit": 12.5,
    }
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {"12280": "Fate of the Vaal"},
        "sides": {"106": "Божественные сферы"},
        "offers": [offer, {**offer, "rub_per_unit": 99.9}],
    }

    with Session(engine) as db:
        snapshot = save_funpay_rub_snapshot(db, parsed, created_ts=1779101864.895)
        rows = db.scalars(select(FunpayRubOffer)).all()

    assert snapshot.offer_count == 1
    assert len(rows) == 1
    assert rows[0].offer_id == "2485611-582-209-12280-106"
    assert rows[0].rub_per_unit == 12.5


def test_latest_funpay_rub_snapshot_skips_empty_newer_snapshot():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    offer = {
        "offer_id": "2485611-582-209-12280-106",
        "offer_url": "https://funpay.com/chips/offer?id=2485611-582-209-12280-106",
        "league": "Fate of the Vaal",
        "league_id": "12280",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "2485611",
        "seller_name": "seller",
        "seller_reviews": 1041,
        "seller_online": True,
        "stock": 400,
        "rub_per_unit": 12.5,
    }

    with Session(engine) as db:
        saved = save_funpay_rub_snapshot(
            db,
            {
                "source_url": "https://funpay.com/chips/209/",
                "servers": {"12280": "Fate of the Vaal"},
                "sides": {"106": "Божественные сферы"},
                "offers": [offer],
            },
            created_ts=1.0,
        )
        save_funpay_rub_snapshot(
            db,
            {
                "source_url": "https://funpay.com/chips/209/",
                "servers": {},
                "sides": {},
                "offers": [],
            },
            created_ts=2.0,
        )
        latest = funpay_market.latest_funpay_rub_snapshot(db)

    assert latest.id == saved.id


def test_collect_funpay_rub_snapshot_rejects_empty_parse(monkeypatch):
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)

    async def fake_fetch():
        return "<html><body>No public table</body></html>"

    monkeypatch.setattr(funpay_market, "fetch_funpay_chips_html", fake_fetch)

    with Session(engine) as db:
        with pytest.raises(RuntimeError, match="no parseable ruble offers"):
            asyncio.run(funpay_market.collect_funpay_rub_snapshot(db))
        snapshots = db.scalar(select(func.count()).select_from(funpay_market.FunpayRubSnapshot))

    assert snapshots == 0


def test_ensure_funpay_rub_snapshot_uses_saved_snapshot_without_live_refresh(monkeypatch):
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {"12280": "Fate of the Vaal"},
        "sides": {"106": "Божественные сферы"},
        "offers": [
            {
                "offer_id": "2485611-582-209-12280-106",
                "offer_url": "https://funpay.com/chips/offer?id=2485611-582-209-12280-106",
                "league": "Fate of the Vaal",
                "league_id": "12280",
                "currency_name": "Божественные сферы",
                "side_id": "106",
                "trade_item_id": "divine",
                "seller_id": "2485611",
                "seller_name": "seller",
                "seller_reviews": 1041,
                "seller_online": True,
                "stock": 400,
                "rub_per_unit": 12.5,
            }
        ],
    }

    async def fail_collect(db):
        raise AssertionError("unexpected live FunPay refresh")

    monkeypatch.setattr(funpay_market, "collect_funpay_rub_snapshot", fail_collect)
    with Session(engine) as db:
        saved = save_funpay_rub_snapshot(db, parsed, created_ts=1.0)
        snapshot, cached = asyncio.run(funpay_market.ensure_funpay_rub_snapshot(db, refresh=True))

    assert cached is True
    assert snapshot.id == saved.id


def test_ensure_funpay_rub_snapshot_does_not_collect_when_empty(monkeypatch):
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)

    async def fail_collect(db):
        raise AssertionError("unexpected live FunPay refresh")

    monkeypatch.setattr(funpay_market, "collect_funpay_rub_snapshot", fail_collect)
    with Session(engine) as db:
        snapshot, cached = asyncio.run(funpay_market.ensure_funpay_rub_snapshot(db, refresh=True))

    assert cached is False
    assert snapshot is None


def test_funpay_league_key_matches_trade2_league_names():
    assert funpay_league_key("Fate of the Vaal") == funpay_league_key("Fate of the Vaal")
    assert funpay_league_key("HC Fate of the Vaal") == funpay_league_key("Fate of the Vaal [Hardcore]")
    assert funpay_league_key("Return of the Ancients") == funpay_league_key("Runes of Aldur")
    assert funpay_league_key("Return of the Ancients [Hardcore]") == funpay_league_key("HC Runes of Aldur")
    assert funpay_league_key("Standard") == funpay_league_key("[Standard]")
    assert funpay_league_key("Hardcore") == funpay_league_key("[Hardcore]")


def test_funpay_context_uses_trade2_league_mapping_for_funpay_rows():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    base_offer = {
        "offer_id": "offer-softcore",
        "offer_url": "https://funpay.com/chips/offer?id=offer-softcore",
        "league": "Fate of the Vaal",
        "league_id": "12280",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "seller-softcore",
        "seller_name": "softcore",
        "seller_reviews": 100,
        "seller_online": True,
        "stock": 100,
        "rub_per_unit": 10.0,
    }
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {
            "12280": "Fate of the Vaal",
            "12281": "Fate of the Vaal [Hardcore]",
            "10980": "[Hardcore]",
            "10979": "[Standard]",
        },
        "sides": {"106": "Божественные сферы"},
        "offers": [
            base_offer,
            {
                **base_offer,
                "offer_id": "offer-hardcore-challenge",
                "league": "Fate of the Vaal [Hardcore]",
                "league_id": "12281",
                "seller_id": "seller-hardcore-challenge",
                "seller_name": "hardcore-challenge",
                "rub_per_unit": 20.0,
            },
            {
                **base_offer,
                "offer_id": "offer-standard",
                "league": "[Standard]",
                "league_id": "10979",
                "seller_id": "seller-standard",
                "seller_name": "standard",
                "rub_per_unit": 30.0,
            },
            {
                **base_offer,
                "offer_id": "offer-hardcore",
                "league": "[Hardcore]",
                "league_id": "10980",
                "seller_id": "seller-hardcore",
                "seller_name": "hardcore",
                "rub_per_unit": 40.0,
            },
        ],
    }

    with Session(engine) as db:
        snapshot = save_funpay_rub_snapshot(db, parsed, created_ts=1779101864.895)
        hardcore_challenge = build_funpay_rub_context(db, snapshot, league="HC Fate of the Vaal")
        standard = build_funpay_rub_context(db, snapshot, league="Standard")
        hardcore = build_funpay_rub_context(db, snapshot, league="Hardcore")

    assert hardcore_challenge["focus"]["league"] == "Fate of the Vaal [Hardcore]"
    assert hardcore_challenge["focus"]["market_price"] == 20.0
    assert hardcore_challenge["funpay_league"]["matched"] is True
    assert hardcore_challenge["funpay_league"]["matched_leagues"][0]["league_id"] == "12281"
    assert standard["focus"]["league"] == "[Standard]"
    assert standard["focus"]["market_price"] == 30.0
    assert hardcore["focus"]["league"] == "[Hardcore]"
    assert hardcore["focus"]["market_price"] == 40.0


def test_funpay_context_builds_history_only_for_target_currency(monkeypatch):
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    base_offer = {
        "offer_id": "offer-divine",
        "offer_url": "https://funpay.com/chips/offer?id=offer-divine",
        "league": "Fate of the Vaal",
        "league_id": "12280",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "seller-divine",
        "seller_name": "divine",
        "seller_reviews": 100,
        "seller_online": True,
        "stock": 100,
        "rub_per_unit": 10.0,
    }
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {"12280": "Fate of the Vaal"},
        "sides": {"106": "Божественные сферы", "105": "Сферы возвышения"},
        "offers": [
            base_offer,
            {
                **base_offer,
                "offer_id": "offer-exalted",
                "currency_name": "Сферы возвышения",
                "side_id": "105",
                "trade_item_id": "exalted",
                "seller_id": "seller-exalted",
                "seller_name": "exalted",
                "rub_per_unit": 1.0,
            },
        ],
    }
    history_calls = []

    def fake_history_points(db, *, league, trade_item_id, since_ts, limit=500):
        history_calls.append(trade_item_id)
        return []

    monkeypatch.setattr(funpay_market, "_history_points", fake_history_points)
    with Session(engine) as db:
        snapshot = save_funpay_rub_snapshot(db, parsed, created_ts=1779101864.895)
        context = build_funpay_rub_context(db, snapshot, league="Fate of the Vaal", target_currency="divine")

    assert history_calls == ["divine"]
    assert set(context["by_currency"]) == {"divine", "exalted"}


def test_aggregate_funpay_offers_trims_price_outlier():
    class Offer:
        def __init__(self, price, stock, seller, online=True):
            self.rub_per_unit = price
            self.stock = stock
            self.seller_name = seller
            self.seller_id = ""
            self.offer_id = seller
            self.seller_online = online

    offers = [
        Offer(price, 10, f"seller-{index}", index % 2 == 0)
        for index, price in enumerate([10, 11, 12, 13, 14, 15, 16, 100], start=1)
    ]

    stats = aggregate_funpay_offers(offers)

    assert stats["best"] == 10
    assert stats["median"] == 13.5
    assert stats["trimmed_median"] == 13.5
    assert stats["market_price"] == 13
    assert stats["low_market_offers"] == 7
    assert stats["ignored_high_offers"] == 1
    assert stats["offers"] == 8
    assert stats["seller_count"] == 8
    assert stats["online_sellers"] == 4
    assert stats["listed_stock"] == 80


def test_aggregate_funpay_offers_uses_liquid_low_market():
    class Offer:
        def __init__(self, price, stock, seller):
            self.rub_per_unit = price
            self.stock = stock
            self.seller_name = seller
            self.seller_id = ""
            self.offer_id = seller
            self.seller_online = True

    offers = [
        Offer(3.67, 100_000, "cheap-big"),
        Offer(6.11, 997, "cheap-small"),
        Offer(9.98, 4_472, "low-a"),
        Offer(10.0, 2_900, "low-b"),
        Offer(18.33, 2_000, "expensive-a"),
        Offer(36.66, 22, "expensive-b"),
        Offer(149.08, 45, "stale-a"),
        Offer(611.0, 10_000, "stale-b"),
    ]

    stats = aggregate_funpay_offers(offers)

    assert stats["best"] == 3.67
    assert stats["low_market_offers"] == 4
    assert stats["ignored_high_offers"] == 4
    assert stats["low_market_ceiling"] < 11
    assert stats["market_price"] < 4.5


def test_funpay_calendar_recommendations_find_buy_and_sell_windows():
    base = datetime(2026, 5, 4, 9, tzinfo=timezone.utc)
    points = []
    for week in range(3):
        monday = base + timedelta(days=week * 7)
        wednesday = monday + timedelta(days=2)
        for hour, price in [(9, 10), (10, 11), (18, 16)]:
            ts = (monday + timedelta(hours=hour - 9)).timestamp()
            points.append({"hour_ts": ts, "market_price": price})
        for hour, price in [(9, 20), (20, 31), (21, 32)]:
            ts = (wednesday + timedelta(hours=hour - 9)).timestamp()
            points.append({"hour_ts": ts, "market_price": price})

    recommendations = build_funpay_calendar_recommendations(points)

    expected_buy_weekday = datetime.fromtimestamp(points[0]["hour_ts"], tz=timezone.utc).astimezone().weekday()
    expected_sell_weekday = datetime.fromtimestamp(points[-1]["hour_ts"], tz=timezone.utc).astimezone().weekday()
    expected_buy_hour = datetime.fromtimestamp(points[0]["hour_ts"], tz=timezone.utc).astimezone().hour
    expected_sell_hour = datetime.fromtimestamp(points[-1]["hour_ts"], tz=timezone.utc).astimezone().hour

    assert recommendations["buy"]["weekday"] == expected_buy_weekday
    assert recommendations["sell"]["weekday"] == expected_sell_weekday
    assert any(item["start_hour"] <= expected_buy_hour < item["end_hour"] for item in recommendations["buy"]["hour_intervals"])
    assert any(item["start_hour"] <= expected_sell_hour < item["end_hour"] for item in recommendations["sell"]["hour_intervals"])
    assert recommendations["confidence"] == "insufficient"


def test_funpay_league_key_matches_055_event_league_to_forbidden_rites():
    assert funpay_league_key("0.5.5 Event League") == funpay_league_key("Forbidden Rites")
    assert funpay_league_key("0.5.5 Event League [Hardcore]") == funpay_league_key("HC Forbidden Rites")


def test_parse_funpay_maps_new_greater_perfect_and_hinekora_sides():
    html = """
    <select name="server"><option value="12906">0.5.5 Event League</option></select>
    <select name="side">
      <option value="192">Прядь Хинекоры</option>
      <option value="206">Совершенные сферы возвышения</option>
    </select>
    <a href="https://funpay.com/chips/offer?id=1-192" class="tc-item" data-server="12906" data-side="192" data-online="1">
      <div class="tc-server hidden-xxs">0.5.5 Event League</div>
      <div class="tc-side hidden-xxs">Прядь Хинекоры</div>
      <div class="media media-user online"><div class="media-user-name">lock-seller</div></div>
      <div class="tc-amount">5</div>
      <div class="tc-price"><div>4500 <span class="unit">₽</span></div></div>
    </a>
    <a href="https://funpay.com/chips/offer?id=2-206" class="tc-item" data-server="12906" data-side="206" data-online="1">
      <div class="tc-server hidden-xxs">0.5.5 Event League</div>
      <div class="tc-side hidden-xxs">Совершенные сферы возвышения</div>
      <div class="media media-user online"><div class="media-user-name">ex-seller</div></div>
      <div class="tc-amount">100</div>
      <div class="tc-price"><div>12.5 <span class="unit">₽</span></div></div>
    </a>
    """
    parsed = parse_funpay_chips_html(html)
    by_id = {o["offer_id"]: o for o in parsed["offers"]}
    assert by_id["1-192"]["trade_item_id"] == "hinekoras-lock"
    assert by_id["2-206"]["trade_item_id"] == "perfect-exalted-orb"


def test_aggregate_funpay_offers_resists_fake_billion_stock_and_computes_online_ref():
    class Offer:
        def __init__(self, price, stock, seller, online=True):
            self.rub_per_unit = price
            self.stock = stock
            self.seller_name = seller
            self.seller_id = seller
            self.offer_id = f"{seller}-{price}"
            self.seller_online = online

    offers = [
        Offer(0.21, 1, "bait-one-unit", True),
        Offer(0.35, 3300, "s1", True),
        Offer(0.36, 800, "s2", False),
        Offer(0.38, 2156, "s3", True),
        Offer(0.39, 17500, "s4", True),
        Offer(0.45, 5800, "s5", True),
        Offer(0.46, 500, "s6", True),
        Offer(0.49, 99999, "s7", True),
        Offer(0.54, 9_842_202, "fake-1", True),
        Offer(0.67, 987_853_155, "fake-2", False),
        Offer(0.74, 1_000_000_000, "fake-3", True),
        *[Offer(1.0 + i * 0.2, 500, f"high-{i}", True) for i in range(10)],
    ]

    stats = aggregate_funpay_offers(offers)

    # Ни фейковый stock=1e9, ни 1-unit байт не должны исказить ориентир в 2 раза
    assert stats["market_price"] < 0.50
    assert 0.35 <= stats["online_reference_price"] <= 0.45
    assert stats["listed_stock"] < 500_000
    assert stats["thin_market"] is False
    assert stats["online_low_sellers"] >= 5


def test_save_backfill_and_compact_funpay_rub_aggregates():
    from app.db.models import FunpayRubAggregate

    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    offer = {
        "offer_id": "2485611-106",
        "offer_url": "https://funpay.com/chips/offer?id=2485611-106",
        "league": "0.5.5 Event League",
        "league_id": "12906",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "2485611",
        "seller_name": "seller-1",
        "seller_reviews": 100,
        "seller_online": True,
        "stock": 400,
        "rub_per_unit": 0.25,
    }
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {"12906": "0.5.5 Event League"},
        "sides": {"106": "Божественные сферы"},
        "offers": [offer],
    }

    now_ts = 1_800_000_000.0
    old_ts = now_ts - 15 * 86400

    with Session(engine) as db:
        old_snap = save_funpay_rub_snapshot(db, parsed, created_ts=old_ts)
        new_snap = save_funpay_rub_snapshot(db, parsed, created_ts=now_ts)
        # При сохранении агрегаты уже записаны и raw_json не раздувает таблицу
        aggs = db.scalars(select(FunpayRubAggregate)).all()
        raw_offers = db.scalars(select(FunpayRubOffer)).all()
        assert len(aggs) == 2
        assert all(row.raw_json is None for row in raw_offers)

        # Удаляем агрегаты и проверяем идемпотентный backfill
        db.query(FunpayRubAggregate).delete()
        db.commit()
        bf = funpay_market.backfill_funpay_rub_aggregates(db, batch_snapshots=1)
        assert bf["snapshots_processed"] == 2
        assert bf["aggregates_written"] == 2
        assert bf["remaining_snapshots"] == 0

        # Компакция удаляет сырые офферы только для старого снимка, сохраняя последний и все агрегаты
        comp = funpay_market.compact_funpay_rub_offers(db, retain_days=7, now_ts=now_ts)
        assert comp["snapshots_pruned"] == 1
        assert comp["offers_deleted"] == 1
        remaining_offers = db.scalars(select(FunpayRubOffer)).all()
        assert len(remaining_offers) == 1
        assert remaining_offers[0].snapshot_id == new_snap.id
        assert db.scalar(select(func.count()).select_from(FunpayRubAggregate)) == 2
        assert old_snap.id != new_snap.id


def test_detrended_dynamics_detects_weekend_lift_despite_strong_downtrend():
    from app.funpay_analytics import build_funpay_dynamics_analytics

    # 3 полные недели: сильный нисходящий тренд -2%/день, но в Пт–Вс +8% относительно тренда.
    # Наивное среднее по дням недели ошибочно показало бы, что выходные дешевле начала недели!
    base = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)  # Понедельник
    points = []
    for day_idx in range(21):
        dt = base + timedelta(days=day_idx)
        trend_price = 100.0 * (0.98 ** day_idx)
        multiplier = 1.08 if dt.weekday() in (4, 5, 6) else 1.0
        for hour_offset in (0, 4, 8):
            ts = (dt + timedelta(hours=hour_offset)).timestamp()
            points.append({"created_ts": ts, "market_price": trend_price * multiplier})

    dyn = build_funpay_dynamics_analytics(points, tz=timezone.utc)

    assert dyn["coverage"]["observed_days"] == 21
    assert dyn["trend"]["direction"] == "down"
    assert dyn["trend"]["slope_pct_per_day"] < -1.0
    assert dyn["weekend_effect"]["paired_weeks"] == 3
    assert dyn["weekend_effect"]["bias"] == "weekend_higher"
    assert dyn["weekend_effect"]["shrunk_contrast_pct"] > 3.0
    assert dyn["forecast"]["status"] == "ok"
    assert dyn["forecast"]["confidence"] in ("medium", "high")


def test_dynamics_ignores_short_midnight_spillover_and_avoids_cross_league_pseudoreplication():
    from app.funpay_analytics import build_funpay_dynamics_analytics

    # 4-часовая вечерняя сессия через полночь не должна давать дневной тренд
    base = datetime(2026, 12, 1, 22, tzinfo=timezone.utc)
    short_points = [
        {"created_ts": (base + timedelta(hours=h)).timestamp(), "market_price": 1.0 - 0.05 * h}
        for h in range(4)
    ]
    short_dyn = build_funpay_dynamics_analytics(short_points, tz=timezone.utc)
    assert short_dyn["trend"]["direction"] == "unknown"
    assert short_dyn["trend"]["slope_pct_per_day"] is None
    assert short_dyn["forecast"]["status"] == "insufficient_data"

    # Две разные лиги в одну и ту же календарную неделю должны считаться как 1 уникальная календарная неделя
    week_start = datetime(2026, 5, 11, 12, tzinfo=timezone.utc)  # Понедельник
    same_week = [
        {
            "created_ts": (week_start + timedelta(days=d)).timestamp(),
            "market_price": 10.0 * (1.1 if d >= 4 else 1.0),
        }
        for d in range(7)
    ]
    dyn = build_funpay_dynamics_analytics(
        short_points,
        cross_league_series={"league_a": same_week, "league_b": same_week, "league_c": same_week},
        tz=timezone.utc,
    )
    cross = dyn["cross_league_reference"]
    assert cross["weekend_effect"]["paired_weeks"] == 1
    assert cross["weekend_effect"]["paired_league_weeks"] == 3
    assert cross["weekend_effect"]["bias"] == "insufficient_data"


def test_parse_funpay_handles_void_img_and_br_tags_inside_offers():
    html = """
    <a href="https://funpay.com/chips/offer?id=offer-1" class="tc-item" data-server="12906" data-side="106" data-online="1">
      <div class="tc-server hidden-xxs">0.5.5 Event League<br></div>
      <div class="tc-side hidden-xxs"><img src="/icon.png">Божественные сферы</div>
      <div class="media media-user online"><div class="media-user-name">seller-one</div></div>
      <div class="tc-amount">100</div>
      <div class="tc-price"><div>0.25 <span class="unit">₽</span></div></div>
    </a>
    <a href="https://funpay.com/chips/offer?id=offer-2" class="tc-item" data-server="12906" data-side="106" data-online="1">
      <div class="tc-server hidden-xxs">0.5.5 Event League</div>
      <div class="tc-side hidden-xxs">Божественные сферы</div>
      <div class="media media-user online"><div class="media-user-name">seller-two</div></div>
      <div class="tc-amount">200</div>
      <div class="tc-price"><div>0.30 <span class="unit">₽</span></div></div>
    </a>
    """
    parsed = parse_funpay_chips_html(html)
    assert [o["offer_id"] for o in parsed["offers"]] == ["offer-1", "offer-2"]
    assert parsed["offers"][0]["rub_per_unit"] == 0.25
    assert parsed["offers"][1]["rub_per_unit"] == 0.30


def test_calendar_and_cross_league_use_consistent_scales_and_unique_dates():
    from app.funpay_analytics import build_cross_league_seasonality, build_funpay_dynamics_analytics

    # День 1: 3 часа (есть intraday_rel_pct: 10:00=+10%), День 2: 1 час по высокой цене 100₽ (нет intraday_rel_pct).
    # Час без остатка (100₽) не должен побеждать час с остатком (+10%) в одном рейтинге.
    points = [
        {"hour_ts": datetime(2026, 6, 1, 8, tzinfo=timezone.utc).timestamp(), "market_price": 10.0},
        {"hour_ts": datetime(2026, 6, 1, 9, tzinfo=timezone.utc).timestamp(), "market_price": 10.0},
        {"hour_ts": datetime(2026, 6, 1, 10, tzinfo=timezone.utc).timestamp(), "market_price": 11.0},
        {"hour_ts": datetime(2026, 6, 2, 15, tzinfo=timezone.utc).timestamp(), "market_price": 100.0},
    ]
    rec = build_funpay_calendar_recommendations(points, tz=timezone.utc)
    # В выбранном sell-дне (поскольку 2 дня -> detrended) проверяем, что шкалы не перемешаны
    assert rec["sell"] is not None
    assert rec["confidence"] == "insufficient"

    # В cross-league seasonality 3 лиги на одни и те же 7 дат дают unique_dates=7 и days=1 на каждый день недели
    week_start = datetime(2026, 5, 11, 12, tzinfo=timezone.utc)
    same_week = [
        {
            "created_ts": (week_start + timedelta(days=d)).timestamp(),
            "market_price": 10.0 * (1.2 if d >= 4 else 0.8),
        }
        for d in range(7)
    ]
    cross = build_cross_league_seasonality(
        {"league_a": same_week, "league_b": same_week, "league_c": same_week},
        tz=timezone.utc,
    )
    assert cross["unique_dates"] == 7
    assert all(row["days"] == 1 for row in cross["weekdays"])

    # Проверка мультипликативного log-контраста напрямую:
    # остатки -20% (0.8) в будни и +20% (1.2) в выходные => отношение 1.2/0.8 = 1.5 (+50% вперёд, -33.33% назад).
    import math
    from app.funpay_analytics import _forecast_components, _weekend_effect_from_days

    exact_days = []
    for week_idx in range(4):
        for d in range(7):
            day_dt = week_start + timedelta(days=week_idx * 7 + d)
            exact_days.append(
                {
                    "day_obj": day_dt.date(),
                    "weekday": day_dt.weekday(),
                    "log_residual": math.log(1.2) if d >= 4 else math.log(0.8),
                }
            )
    eff = _weekend_effect_from_days(exact_days)
    assert eff["paired_contrast_pct"] == pytest.approx(50.0, abs=0.1)
    # Проверяем мультипликативную согласованность прямого и обратного перехода (a * b == 1)
    _, fwd_pct, _ = _forecast_components(
        latest_slope=0.0,
        latest_segment_days=14,
        weekend_effect=eff,
        target_kind="end_of_week",
        horizon_days=3,
        beats_flat=False,
    )
    _, bwd_pct, _ = _forecast_components(
        latest_slope=0.0,
        latest_segment_days=14,
        weekend_effect=eff,
        target_kind="next_workweek",
        horizon_days=3,
        beats_flat=False,
    )
    assert (1.0 + fwd_pct / 100.0) * (1.0 + bwd_pct / 100.0) == pytest.approx(1.0, abs=1e-6)

    # Проверка ограничения уверенности после разрыва >14 дней:
    # 7 недель старых данных + разрыв 20 дней + всего 2 новых дня => confidence должно быть low
    old_start = datetime(2026, 5, 4, 12, tzinfo=timezone.utc)
    gapped = [
        {
            "created_ts": (old_start + timedelta(days=d)).timestamp(),
            "market_price": 100.0 * (0.99 ** d) * (1.06 if (old_start + timedelta(days=d)).weekday() >= 4 else 1.0),
        }
        for d in range(49)
    ]
    new_start = old_start + timedelta(days=75)
    gapped.extend(
        [
            {"created_ts": new_start.timestamp(), "market_price": 40.0},
            {"created_ts": (new_start + timedelta(days=1)).timestamp(), "market_price": 39.0},
        ]
    )
    dyn = build_funpay_dynamics_analytics(gapped, tz=timezone.utc)
    assert dyn["coverage"]["latest_segment_days"] == 2
    assert dyn["forecast"]["status"] == "early"
    assert dyn["forecast"]["confidence"] == "low"


def test_compact_refuses_incomplete_aggregates_and_backfill_repairs_them():
    from app.db.models import FunpayRubAggregate

    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    base_offer = {
        "offer_id": "1-div",
        "offer_url": "https://funpay.com/chips/offer?id=1-div",
        "league": "0.5.5 Event League",
        "league_id": "12906",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "1",
        "seller_name": "s1",
        "seller_reviews": 10,
        "seller_online": True,
        "stock": 100,
        "rub_per_unit": 0.25,
    }
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {"12906": "0.5.5 Event League"},
        "sides": {"106": "Божественные сферы", "105": "Сферы возвышения"},
        "offers": [
            base_offer,
            {
                **base_offer,
                "offer_id": "2-ex",
                "currency_name": "Сферы возвышения",
                "side_id": "105",
                "trade_item_id": "exalted",
                "rub_per_unit": 0.05,
            },
        ],
    }

    now_ts = 1_800_000_000.0
    old_ts = now_ts - 15 * 86400

    with Session(engine) as db:
        old_snap = save_funpay_rub_snapshot(db, parsed, created_ts=old_ts)
        save_funpay_rub_snapshot(db, parsed, created_ts=now_ts)

        # Имитируем неполный агрегат у старого снимка (удаляем exalted, оставляя только divine)
        db.query(FunpayRubAggregate).filter(
            FunpayRubAggregate.snapshot_id == old_snap.id,
            FunpayRubAggregate.currency_key == "exalted",
        ).delete()
        db.commit()

        # Компакция обязана пропустить неполный снимок и НЕ удалять сырые офферы
        comp_before = funpay_market.compact_funpay_rub_offers(db, retain_days=7, now_ts=now_ts)
        assert comp_before["snapshots_pruned"] == 0
        assert comp_before["snapshots_skipped_incomplete"] == 1
        assert comp_before["offers_deleted"] == 0

        # Backfill обязан обнаружить и полностью пересчитать неполный снимок
        bf = funpay_market.backfill_funpay_rub_aggregates(db, batch_snapshots=10)
        assert bf["snapshots_processed"] == 1
        assert bf["remaining_snapshots"] == 0

        # После восстановления компакция безопасно очищает сырьё старого снимка
        comp_after = funpay_market.compact_funpay_rub_offers(db, retain_days=7, now_ts=now_ts)
        assert comp_after["snapshots_pruned"] == 1
        assert comp_after["snapshots_skipped_incomplete"] == 0
        assert comp_after["offers_deleted"] == 2


def test_online_reference_requires_three_identifiable_sellers_and_partial_backfill_merges_history():
    from app.db.models import FunpayRubAggregate

    class Offer:
        def __init__(self, price, seller_id, seller_name, offer_id):
            self.rub_per_unit = price
            self.stock = 100
            self.seller_id = seller_id
            self.seller_name = seller_name
            self.offer_id = offer_id
            self.seller_online = True

    # 2 идентифицируемых + 2 анонимных (без seller_id/seller_name) не должны давать online_reference_price
    thin = aggregate_funpay_offers(
        [
            Offer(1.0, "s1", "a", "o1"),
            Offer(1.1, "s2", "b", "o2"),
            Offer(1.2, "", "", "o3"),
            Offer(1.3, "", "", "o4"),
        ]
    )
    assert thin["online_reference_price"] is None
    assert thin["thin_market"] is True

    # Частичный backfill не должен скрывать старые снимки, у которых агрегат ещё не построен
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    offer = {
        "offer_id": "1-div",
        "offer_url": "https://funpay.com/chips/offer?id=1-div",
        "league": "0.5.5 Event League",
        "league_id": "12906",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "s1",
        "seller_name": "s1",
        "seller_reviews": 10,
        "seller_online": True,
        "stock": 100,
        "rub_per_unit": 0.25,
    }
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {"12906": "0.5.5 Event League"},
        "sides": {"106": "Божественные сферы"},
        "offers": [offer],
    }
    with Session(engine) as db:
        snap1 = save_funpay_rub_snapshot(db, parsed, created_ts=1_700_000_000.0)
        snap2 = save_funpay_rub_snapshot(db, parsed, created_ts=1_700_010_000.0)
        db.query(FunpayRubAggregate).filter(FunpayRubAggregate.snapshot_id == snap1.id).delete()
        db.commit()

        pts = funpay_market._history_points(
            db,
            league="Forbidden Rites",
            trade_item_id="divine",
            since_ts=0.0,
            limit=0,
        )
        assert [p["snapshot_id"] for p in pts] == [snap1.id, snap2.id]


def test_history_points_caps_raw_fallback_when_many_snapshots_unbackfilled():
    from app.db.models import FunpayRubAggregate

    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(bind=engine)
    offer = {
        "offer_id": "1-div",
        "offer_url": "https://funpay.com/chips/offer?id=1-div",
        "league": "0.5.5 Event League",
        "league_id": "12906",
        "currency_name": "Божественные сферы",
        "side_id": "106",
        "trade_item_id": "divine",
        "seller_id": "s1",
        "seller_name": "s1",
        "seller_reviews": 10,
        "seller_online": True,
        "stock": 100,
        "rub_per_unit": 0.25,
    }
    parsed = {
        "source_url": "https://funpay.com/chips/209/",
        "servers": {"12906": "0.5.5 Event League"},
        "sides": {"106": "Божественные сферы"},
        "offers": [offer],
    }
    with Session(engine) as db:
        for i in range(35):
            save_funpay_rub_snapshot(db, parsed, created_ts=1_700_000_000.0 + i * 3600)
        # Удаляем все агрегаты — имитируем сервер до завершения backfill
        db.query(FunpayRubAggregate).delete()
        db.commit()

        pts = funpay_market._history_points(
            db,
            league="Forbidden Rites",
            trade_item_id="divine",
            since_ts=0.0,
            limit=0,
        )
        # Живой запрос ограничен MAX_RAW_FALLBACK_SNAPSHOTS, не сканируя тысячи старых raw-снимков
        assert len(pts) == funpay_market.MAX_RAW_FALLBACK_SNAPSHOTS
