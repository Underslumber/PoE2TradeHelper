from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import math
import re
import statistics
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.config import USER_AGENT
from app.db.models import FunpayRubAggregate, FunpayRubOffer, FunpayRubSnapshot, MarketHistory
from app.db.session import get_session
from app.funpay_analytics import (
    build_funpay_calendar_recommendations,
    build_funpay_dynamics_analytics,
    hourly_history,
)
from app.http_client import outbound_httpx_client
from app.market_snapshots import (
    DEFAULT_EARLY_DAYS,
    DEFAULT_EARLY_INTERVAL_MINUTES,
    DEFAULT_INTERVAL_MINUTES,
    market_snapshot_interval_seconds,
)

FUNPAY_POE2_CHIPS_URL = "https://funpay.com/chips/209/"
FUNPAY_CONTEXT_SCHEMA_VERSION = "funpay-rub-market/v4"
FUNPAY_AGGREGATE_METHODOLOGY_VERSION = "v2"
FUNPAY_RUB_CURRENCY_COOKIE = "cy=rub"

FUNPAY_LEAGUE_ALIASES = {
    "return of the ancients": "runes of aldur",
    "0.5.5 event league": "forbidden rites",
    "0.5.5": "forbidden rites",
}

# Предзаказы на FunPay до запуска лиги имеют 1–2 заглушечных лота по завышенной цене;
# исключаем их из многодневных рядов динамики и сезонности.
FUNPAY_PRELAUNCH_CUTOFFS = {
    "return of the ancients": datetime(2026, 5, 29, tzinfo=timezone.utc).timestamp(),
    "conquerors of wraeclast": datetime(2026, 12, 11, 19, 0, tzinfo=timezone.utc).timestamp(),
}

FUNPAY_SIDE_TO_TRADE_ID = {
    "101": "alch",
    "102": "transmute",
    "103": "aug",
    "104": "regal",
    "105": "exalted",
    "106": "divine",
    "107": "chaos",
    "108": "annul",
    "109": "chance",
    "110": "vaal",
    "111": "artificers",
    "112": "gcp",
    "113": "bauble",
    "114": "whetstone",
    "115": "scrap",
    "116": "lesser-jewellers-orb",
    "117": "greater-jewellers-orb",
    "118": "perfect-jewellers-orb",
    "119": "etcher",
    "174": "fracturing-orb",
    "192": "hinekoras-lock",
    "197": "greater-orb-of-transmutation",
    "198": "perfect-orb-of-transmutation",
    "199": "greater-orb-of-augmentation",
    "200": "perfect-orb-of-augmentation",
    "201": "greater-chaos-orb",
    "202": "perfect-chaos-orb",
    "203": "greater-regal-orb",
    "204": "perfect-regal-orb",
    "205": "greater-exalted-orb",
    "206": "perfect-exalted-orb",
}

PRIMARY_TRADE_IDS = ("divine", "exalted", "chaos", "annul", "hinekoras-lock")
PRICE_RE = re.compile(r"[-+]?\d+(?:[\s\u00a0]\d{3})*(?:[.,]\d+)?|[-+]?\d+")
WHITESPACE_RE = re.compile(r"\s+")
SELLER_ID_RE = re.compile(r"/users/(\d+)/?")

# Продавцы на FunPay нередко вводят 999_999_999 или 1_000_000_000 как «бесконечный» остаток.
# Ограничиваем вес одного лота и фильтруем явно фиктивные остатки при расчёте суммарного запаса.
MAX_STOCK_WEIGHT = 100_000.0
FAKE_STOCK_THRESHOLD = 950_000.0
MAX_RAW_FALLBACK_SNAPSHOTS = 24
BACKGROUND_BACKFILL_BATCH = 25
HTML_VOID_TAGS = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_text(value: str) -> str:
    return WHITESPACE_RE.sub(" ", value).strip()


def _number(value: str | None) -> float | None:
    if not value:
        return None
    match = PRICE_RE.search(value.replace("\u00a0", " "))
    if not match:
        return None
    normalized = match.group(0).replace(" ", "").replace(",", ".")
    try:
        return float(normalized)
    except ValueError:
        return None


def _int_number(value: str | None) -> int | None:
    number = _number(value)
    return int(number) if number is not None else None


def _seller_id_from_href(value: str | None) -> str:
    if not value:
        return ""
    match = SELLER_ID_RE.search(value)
    return match.group(1) if match else ""


def _offer_id_from_href(value: str | None) -> str:
    if not value:
        return ""
    parsed = urlparse(value)
    offer_id = parse_qs(parsed.query).get("id", [""])[0]
    return offer_id or value.rsplit("/", 1)[-1]


def _dedupe_funpay_offers(offers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    unique_offers = []
    seen_offer_ids = set()
    for offer in offers:
        offer_id = str(offer.get("offer_id") or "")
        if not offer_id or offer_id in seen_offer_ids:
            continue
        seen_offer_ids.add(offer_id)
        unique_offers.append(offer)
    return unique_offers


def funpay_league_key(value: str | None) -> str:
    text = re.sub(r"[\[\]()]|[-_]+", " ", str(value or "").lower())
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return ""
    hardcore = False
    if text.startswith("hc "):
        hardcore = True
        text = text[3:].strip()
    tokens = text.split()
    if "hardcore" in tokens:
        hardcore = True
        tokens = [token for token in tokens if token != "hardcore"]
        text = " ".join(tokens).strip()
    text = FUNPAY_LEAGUE_ALIASES.get(text, text)
    if hardcore:
        return f"hardcore:{text}" if text else "hardcore"
    return text


def _funpay_league_matches(funpay_league: str | None, trade_league: str | None) -> bool:
    trade_key = funpay_league_key(trade_league)
    return not trade_key or funpay_league_key(funpay_league) == trade_key


def _is_prelaunch_placeholder(league: str | None, created_ts: float, offer_count: int) -> bool:
    normalized = re.sub(r"\s+", " ", str(league or "").lower()).strip()
    cutoff = FUNPAY_PRELAUNCH_CUTOFFS.get(normalized)
    if cutoff is None:
        return False
    return created_ts < cutoff and offer_count < 5


def _currency_key_for(trade_item_id: str | None, side_id: str | None) -> str:
    if trade_item_id:
        return str(trade_item_id)
    mapped = FUNPAY_SIDE_TO_TRADE_ID.get(str(side_id or ""))
    if mapped:
        return mapped
    return f"funpay-side-{side_id or 'unknown'}"


class _FunpayChipsHTMLParser(HTMLParser):
    """Однопроходный потоковый парсер витрины FunPay без BeautifulSoup."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.servers: dict[str, str] = {}
        self.sides: dict[str, str] = {}
        self.offers: list[dict[str, Any]] = []

        self._select_name: str | None = None
        self._option_value: str | None = None
        self._option_buf: list[str] = []

        self._in_item = False
        self._item_depth = 0
        self._item: dict[str, Any] = {}
        self._capture_field: str | None = None
        self._capture_depth = 0
        self._capture_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "select":
            name = attr_map.get("name")
            if name in ("server", "side"):
                self._select_name = name
            return

        if self._select_name and tag == "option":
            val = attr_map.get("value")
            if val:
                self._option_value = str(val)
                self._option_buf = []
            return

        if not self._in_item:
            if tag == "a":
                classes = (attr_map.get("class") or "").split()
                if "tc-item" in classes:
                    self._in_item = True
                    self._item_depth = 1
                    data_online = attr_map.get("data-online")
                    self._item = {
                        "href": attr_map.get("href") or "",
                        "league_id": str(attr_map.get("data-server") or ""),
                        "side_id": str(attr_map.get("data-side") or ""),
                        "seller_online": bool(data_online and data_online not in ("0", "false")),
                        "server_main": "",
                        "server_inside": "",
                        "side_main": "",
                        "side_inside": "",
                        "seller_href": "",
                        "seller_name": "",
                        "seller_reviews": "",
                        "stock": "",
                        "price": "",
                    }
                    self._capture_field = None
            return

        tag_lower = tag.lower()
        classes = set((attr_map.get("class") or "").split())

        if "media-user" in classes and "online" in classes:
            self._item["seller_online"] = True
        if "avatar-photo" in classes and not self._item["seller_href"]:
            self._item["seller_href"] = attr_map.get("data-href") or ""

        # Пустые HTML-элементы (<img>, <br>, <input> и т.п.) не имеют закрывающего тега
        # и не должны увеличивать глубину вложенности лота.
        if tag_lower in HTML_VOID_TAGS:
            return

        self._item_depth += 1

        if self._capture_field is None:
            field = None
            if "tc-price" in classes:
                field = "price"
            elif "tc-amount" in classes:
                field = "stock"
            elif "tc-server" in classes and "hidden-xxs" in classes:
                field = "server_main"
            elif "tc-server-inside" in classes:
                field = "server_inside"
            elif "tc-side" in classes and "hidden-xxs" in classes:
                field = "side_main"
            elif "tc-side-inside" in classes:
                field = "side_inside"
            elif "media-user-name" in classes:
                field = "seller_name"
            elif "rating-mini-count" in classes:
                field = "seller_reviews"

            if field and not self._item.get(field):
                self._capture_field = field
                self._capture_depth = self._item_depth
                self._capture_buf = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self._in_item:
            return
        attr_map = dict(attrs)
        classes = set((attr_map.get("class") or "").split())
        if "avatar-photo" in classes and not self._item["seller_href"]:
            self._item["seller_href"] = attr_map.get("data-href") or ""

    def handle_data(self, data: str) -> None:
        if self._option_value is not None:
            self._option_buf.append(data)
        elif self._capture_field is not None:
            self._capture_buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._select_name:
            if tag == "option" and self._option_value is not None:
                text = _clean_text(" ".join(self._option_buf))
                if self._select_name == "server":
                    self.servers[self._option_value] = text
                else:
                    self.sides[self._option_value] = text
                self._option_value = None
                self._option_buf = []
                return
            if tag == "select":
                self._select_name = None
                self._option_value = None
                self._option_buf = []
                return

        if not self._in_item:
            return
        if tag.lower() in HTML_VOID_TAGS:
            return

        if self._capture_field is not None and self._item_depth == self._capture_depth:
            self._item[self._capture_field] = _clean_text(" ".join(self._capture_buf))
            self._capture_field = None
            self._capture_buf = []

        self._item_depth -= 1
        if self._item_depth <= 0:
            self._finalize_item()
            self._in_item = False
            self._item = {}
            self._capture_field = None

    def _finalize_item(self) -> None:
        item = self._item
        price_text = item.get("price") or ""
        rub_per_unit = _number(price_text)
        if rub_per_unit is None or rub_per_unit <= 0 or "₽" not in price_text:
            return

        side_id = item.get("side_id") or ""
        league_id = item.get("league_id") or ""
        league = item.get("server_main") or item.get("server_inside") or self.servers.get(league_id, "")
        currency_name = item.get("side_main") or item.get("side_inside") or self.sides.get(side_id, "")
        offer_id = _offer_id_from_href(item.get("href"))
        if not (offer_id and league and currency_name):
            return

        self.offers.append(
            {
                "offer_id": offer_id,
                "offer_url": item.get("href") or "",
                "league": league,
                "league_id": league_id,
                "currency_name": currency_name,
                "side_id": side_id,
                "trade_item_id": FUNPAY_SIDE_TO_TRADE_ID.get(side_id),
                "seller_id": _seller_id_from_href(item.get("seller_href")),
                "seller_name": item.get("seller_name") or "",
                "seller_reviews": _int_number(item.get("seller_reviews")),
                "seller_online": bool(item.get("seller_online")),
                "stock": _number(item.get("stock")),
                "rub_per_unit": rub_per_unit,
            }
        )


def parse_funpay_chips_html(html: str, *, source_url: str = FUNPAY_POE2_CHIPS_URL) -> dict[str, Any]:
    parser = _FunpayChipsHTMLParser()
    parser.feed(html)
    parser.close()
    return {
        "source_url": source_url,
        "servers": parser.servers,
        "sides": parser.sides,
        "offers": _dedupe_funpay_offers(parser.offers),
    }


async def fetch_funpay_chips_html(url: str = FUNPAY_POE2_CHIPS_URL) -> str:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "ru,en;q=0.8",
        "Cookie": FUNPAY_RUB_CURRENCY_COOKIE,
    }
    async with outbound_httpx_client(headers=headers, follow_redirects=True, timeout=30) as client:
        response = await client.get(url)
        response.raise_for_status()
        return response.text


def _snapshot_summary(parsed: dict[str, Any], offers: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    offers = _dedupe_funpay_offers(parsed.get("offers") or []) if offers is None else offers
    return {
        "servers": parsed.get("servers") or {},
        "sides": parsed.get("sides") or {},
        "offer_count": len(offers),
        "mapped_offer_count": sum(1 for offer in offers if offer.get("trade_item_id")),
    }


def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    index = min(len(values) - 1, max(0, int(round((len(values) - 1) * q))))
    return values[index]


def _get_field(offer: Any, name: str, default: Any = None) -> Any:
    if isinstance(offer, dict):
        return offer.get(name, default)
    return getattr(offer, name, default)


def _offer_seller_key(offer: Any) -> str:
    return str(
        _get_field(offer, "seller_id")
        or _get_field(offer, "seller_name")
        or _get_field(offer, "offer_id")
        or ""
    )


def _offer_price_stock(offer: Any) -> tuple[float, float] | None:
    raw_price = _get_field(offer, "rub_per_unit")
    try:
        price = float(raw_price or 0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(price) or price <= 0:
        return None
    raw_stock = _get_field(offer, "stock")
    try:
        stock = float(raw_stock or 0)
    except (TypeError, ValueError):
        stock = 0.0
    if not math.isfinite(stock) or stock < 0:
        stock = 0.0
    return price, stock


def _dedupe_by_seller_cheapest(
    records: list[tuple[Any, float, float]],
) -> list[tuple[Any, float, float]]:
    """Оставляем по одному самому дешёвому предложению на независимого продавца."""
    seen: set[str] = set()
    unique: list[tuple[Any, float, float]] = []
    for item in records:
        seller_key = _offer_seller_key(item[0])
        if seller_key:
            if seller_key in seen:
                continue
            seen.add(seller_key)
        unique.append(item)
    return unique


def _capped_stock_weight(stock: float, cap: float, median_normal: float) -> float:
    if stock <= 0:
        return 0.0
    if stock >= FAKE_STOCK_THRESHOLD:
        return min(cap, median_normal)
    return min(stock, cap)


def _weighted_price(records: list[tuple[Any, float, float]]) -> float | None:
    if not records:
        return None
    normal_stocks = sorted(
        stock for _, _, stock in records if 0 < stock < FAKE_STOCK_THRESHOLD
    )
    if normal_stocks:
        median_normal = statistics.median(normal_stocks)
        p75_normal = _quantile(normal_stocks, 0.75) or median_normal
        # При плотном рынке (>=5 лотов) не даём одному лоту перевешивать весь низ рынка.
        cap = (
            min(MAX_STOCK_WEIGHT, max(p75_normal * 3.0, 1_000.0))
            if len(records) >= 5
            else MAX_STOCK_WEIGHT
        )
    else:
        median_normal = 1.0
        cap = MAX_STOCK_WEIGHT

    weighted = [
        (price, _capped_stock_weight(stock, cap, median_normal))
        for _, price, stock in records
        if stock > 0
    ]
    total_weight = sum(weight for _, weight in weighted)
    if total_weight > 0:
        return sum(price * weight for price, weight in weighted) / total_weight
    prices = [price for _, price, _ in records]
    return statistics.median(prices) if prices else None


def _identifiable_seller_key(offer: Any) -> str:
    return str(_get_field(offer, "seller_id") or _get_field(offer, "seller_name") or "").strip()


def _online_reference(records: list[tuple[Any, float, float]]) -> tuple[float | None, int]:
    """Медиана 3 самых дешёвых независимых идентифицируемых онлайн-продавцов (1 продавец = 1 голос)."""
    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    unique_online: list[tuple[Any, float, float]] = []
    for item in records:
        if not bool(_get_field(item[0], "seller_online")):
            continue
        seller_id = str(_get_field(item[0], "seller_id") or "").strip()
        seller_name = str(_get_field(item[0], "seller_name") or "").strip().lower()
        if not seller_id and not seller_name:
            continue
        if (seller_id and seller_id in seen_ids) or (seller_name and seller_name in seen_names):
            continue
        if seller_id:
            seen_ids.add(seller_id)
        if seller_name:
            seen_names.add(seller_name)
        unique_online.append(item)
    if not unique_online:
        return None, 0
    # Отсекаем явные 1-unit приманки, если хватает нормальных онлайн-лотов.
    multi_unit = [item for item in unique_online if item[2] >= 2.0 or item[2] == 0.0]
    pool = multi_unit if len(multi_unit) >= 3 else unique_online
    best_online = pool[0][1]
    in_band = [item for item in pool if item[1] <= best_online * 1.45]
    if len(pool) < 3:
        return None, len(in_band)
    prices = [price for _, price, _ in pool[:3]]
    return statistics.median(prices), len(in_band)


def _low_market_records(offers: list[Any]) -> tuple[list[tuple[Any, float, float]], float | None]:
    records: list[tuple[Any, float, float]] = []
    for offer in offers:
        price_stock = _offer_price_stock(offer)
        if not price_stock:
            continue
        price, stock = price_stock
        records.append((offer, price, stock))
    records.sort(key=lambda item: item[1])
    if not records:
        return [], None

    prices = [price for _, price, _ in records]
    best = prices[0]
    p10 = _quantile(prices, 0.1) or best
    p25 = _quantile(prices, 0.25) or p10
    raw_ceiling = max(best * 1.4, p10 * 1.75, p25)

    # При глубоком рынке (>=15 лотов) якорим плотный коридор на 3-й самой дешёвой цене,
    # чтобы одиночный байт-лот не сбивал потолок, и не раздуваем потолок до p25/p10*1.75.
    anchor = prices[min(2, len(prices) - 1)]
    tight_ceiling = anchor * 1.5
    tight_selected = [item for item in records if item[1] <= tight_ceiling]
    if len(records) >= 15 and len(tight_selected) >= 6:
        ceiling = min(raw_ceiling, tight_ceiling)
    else:
        ceiling = raw_ceiling

    selected = [item for item in records if item[1] <= ceiling]
    minimum = min(len(records), 3)
    if len(selected) < minimum:
        selected = records[:minimum]
        ceiling = selected[-1][1]
    return selected, ceiling


def aggregate_funpay_offers(offers: list[Any]) -> dict[str, Any]:
    records: list[tuple[Any, float, float]] = []
    for offer in offers:
        price_stock = _offer_price_stock(offer)
        if not price_stock:
            continue
        records.append((offer, price_stock[0], price_stock[1]))
    records.sort(key=lambda item: item[1])
    if not records:
        return {}

    prices = [price for _, price, _ in records]
    realistic_stocks = [stock for _, _, stock in records if 0 < stock < FAKE_STOCK_THRESHOLD]
    sellers = {_offer_seller_key(offer) for offer, _, _ in records}
    online_sellers = {
        _offer_seller_key(offer)
        for offer, _, _ in records
        if bool(_get_field(offer, "seller_online"))
    }

    trimmed = prices
    if len(prices) >= 8:
        trim = max(1, int(len(prices) * 0.1))
        trimmed = prices[trim:-trim] or prices

    low_records, low_ceiling = _low_market_records([offer for offer, _, _ in records])
    low_unique = _dedupe_by_seller_cheapest(low_records)
    low_stocks = [stock for _, _, stock in low_records if 0 < stock < FAKE_STOCK_THRESHOLD]
    low_sellers = {_offer_seller_key(offer) for offer, _, _ in low_records}
    low_price = _weighted_price(low_unique)
    online_ref_price, online_low_sellers = _online_reference(records)

    ignored_high = max(0, len(prices) - len(low_records))
    total_realistic = sum(realistic_stocks) if realistic_stocks else None
    low_realistic = sum(low_stocks) if low_stocks else None
    ignored_high_stock = (
        max(0.0, total_realistic - (low_realistic or 0.0))
        if total_realistic is not None
        else None
    )

    return {
        "best": prices[0],
        "p10": _quantile(prices, 0.1),
        "median": statistics.median(prices),
        "trimmed_median": statistics.median(trimmed),
        "market_price": low_price,
        "online_reference_price": online_ref_price,
        "price_basis": "low_market_capped",
        "low_market_ceiling": low_ceiling,
        "low_market_offers": len(low_records),
        "low_market_sellers": len(low_sellers),
        "online_low_sellers": online_low_sellers,
        "low_market_stock": low_realistic,
        "ignored_high_offers": ignored_high,
        "ignored_high_stock": ignored_high_stock,
        "offers": len(offers),
        "seller_count": len(sellers),
        "online_sellers": len(online_sellers),
        "listed_stock": total_realistic,
        "thin_market": online_low_sellers < 3,
    }


def _build_aggregate_mappings(
    snapshot_id: str,
    created_ts: float,
    created_at: str,
    offers: list[Any],
    *,
    methodology_version: str = FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[Any]] = defaultdict(list)
    for offer in offers:
        league = str(_get_field(offer, "league") or "")
        side_id = str(_get_field(offer, "side_id") or "")
        trade_item_id = _get_field(offer, "trade_item_id") or FUNPAY_SIDE_TO_TRADE_ID.get(side_id)
        if not league:
            continue
        currency_key = _currency_key_for(trade_item_id, side_id)
        grouped[(league, currency_key)].append(offer)

    mappings: list[dict[str, Any]] = []
    for (league, currency_key), group_offers in grouped.items():
        stats = aggregate_funpay_offers(group_offers)
        if not stats or stats.get("market_price") is None:
            continue
        sample = group_offers[0]
        side_id = str(_get_field(sample, "side_id") or "")
        trade_item_id = _get_field(sample, "trade_item_id") or FUNPAY_SIDE_TO_TRADE_ID.get(side_id)
        mappings.append(
            {
                "snapshot_id": snapshot_id,
                "league": league,
                "currency_key": currency_key,
                "methodology_version": methodology_version,
                "league_key": funpay_league_key(league),
                "league_id": str(_get_field(sample, "league_id") or ""),
                "side_id": side_id,
                "trade_item_id": trade_item_id,
                "currency_name": str(_get_field(sample, "currency_name") or currency_key),
                "created_ts": created_ts,
                "created_at": created_at,
                "market_price": float(stats["market_price"]),
                "online_reference_price": stats.get("online_reference_price"),
                "best": float(stats["best"]),
                "p10": stats.get("p10"),
                "median": stats.get("median"),
                "trimmed_median": stats.get("trimmed_median"),
                "low_market_ceiling": stats.get("low_market_ceiling"),
                "low_market_offers": int(stats.get("low_market_offers") or 0),
                "low_market_sellers": int(stats.get("low_market_sellers") or 0),
                "online_low_sellers": int(stats.get("online_low_sellers") or 0),
                "low_market_stock": stats.get("low_market_stock"),
                "ignored_high_offers": int(stats.get("ignored_high_offers") or 0),
                "ignored_high_stock": stats.get("ignored_high_stock"),
                "offers": int(stats.get("offers") or 0),
                "seller_count": int(stats.get("seller_count") or 0),
                "online_sellers": int(stats.get("online_sellers") or 0),
                "listed_stock": stats.get("listed_stock"),
                "thin_market": 1 if stats.get("thin_market") else 0,
                "price_basis": str(stats.get("price_basis") or "low_market_capped"),
            }
        )
    return mappings


def save_funpay_rub_snapshot(
    db: Session,
    parsed: dict[str, Any],
    *,
    created_ts: float | None = None,
) -> FunpayRubSnapshot:
    created_ts = time.time() if created_ts is None else created_ts
    created_at = datetime.fromtimestamp(created_ts, tz=timezone.utc).isoformat()
    offers = _dedupe_funpay_offers(parsed.get("offers") or [])
    summary = _snapshot_summary(parsed, offers)
    snapshot = FunpayRubSnapshot(
        id=f"funpay-rub-{int(created_ts * 1000)}",
        created_at=created_at,
        created_ts=created_ts,
        source_url=parsed.get("source_url") or FUNPAY_POE2_CHIPS_URL,
        offer_count=len(offers),
        mapped_offer_count=summary["mapped_offer_count"],
        raw_json=json.dumps(summary, ensure_ascii=False, separators=(",", ":")),
    )
    db.add(snapshot)
    db.flush()

    if offers:
        # Не дублируем все колонки в raw_json, чтобы экономить ~280 MB в SQLite;
        # массовая вставка через Core executemany работает в 5–10x быстрее ORM db.add.
        offer_rows = [
            {
                "snapshot_id": snapshot.id,
                "offer_id": str(offer["offer_id"]),
                "league": str(offer["league"]),
                "league_id": str(offer.get("league_id") or ""),
                "currency_name": str(offer["currency_name"]),
                "side_id": str(offer["side_id"]),
                "trade_item_id": offer.get("trade_item_id") or FUNPAY_SIDE_TO_TRADE_ID.get(str(offer.get("side_id") or "")),
                "seller_id": str(offer.get("seller_id") or ""),
                "seller_name": str(offer.get("seller_name") or ""),
                "seller_reviews": offer.get("seller_reviews"),
                "seller_online": 1 if offer.get("seller_online") else 0,
                "stock": offer.get("stock"),
                "rub_per_unit": float(offer["rub_per_unit"]),
                "raw_json": None,
            }
            for offer in offers
        ]
        db.execute(insert(FunpayRubOffer), offer_rows)

        agg_rows = _build_aggregate_mappings(
            snapshot.id,
            created_ts,
            created_at,
            offer_rows,
            methodology_version=FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
        )
        if agg_rows:
            db.execute(insert(FunpayRubAggregate), agg_rows)

    db.commit()
    db.refresh(snapshot)
    return snapshot


def _expected_group_counts_from_raw(
    db: Session,
    snap_ids: list[str],
) -> dict[str, dict[tuple[str, str], int]]:
    """Подсчитывает фактический набор групп (league, currency_key) и число валидных офферов из raw-таблицы."""
    result: dict[str, dict[tuple[str, str], int]] = {sid: {} for sid in snap_ids}
    if not snap_ids:
        return result
    rows = db.execute(
        select(
            FunpayRubOffer.snapshot_id,
            FunpayRubOffer.league,
            FunpayRubOffer.side_id,
            FunpayRubOffer.trade_item_id,
            FunpayRubOffer.rub_per_unit,
        ).where(FunpayRubOffer.snapshot_id.in_(snap_ids))
    ).all()
    for snap_id, league, side_id, trade_item_id, price in rows:
        if not league or price is None or not math.isfinite(float(price)) or float(price) <= 0:
            continue
        ckey = _currency_key_for(trade_item_id, side_id)
        groups = result.setdefault(str(snap_id), {})
        key = (str(league), ckey)
        groups[key] = groups.get(key, 0) + 1
    return result


def _actual_group_counts_from_aggregates(
    db: Session,
    snap_ids: list[str],
    methodology_version: str,
) -> dict[str, dict[tuple[str, str], int]]:
    result: dict[str, dict[tuple[str, str], int]] = {sid: {} for sid in snap_ids}
    if not snap_ids:
        return result
    rows = db.execute(
        select(
            FunpayRubAggregate.snapshot_id,
            FunpayRubAggregate.league,
            FunpayRubAggregate.currency_key,
            FunpayRubAggregate.offers,
        ).where(
            FunpayRubAggregate.snapshot_id.in_(snap_ids),
            FunpayRubAggregate.methodology_version == methodology_version,
        )
    ).all()
    for snap_id, league, currency_key, offers in rows:
        groups = result.setdefault(str(snap_id), {})
        groups[(str(league), str(currency_key))] = int(offers or 0)
    return result


def _incomplete_snapshot_rows(
    db: Session,
    methodology_version: str,
    *,
    verify_groups: bool = False,
) -> list[tuple[str, float, str]]:
    """Находит снимки с отсутствующими или неполными пред-агрегатами (новые сначала, без полного скана raw)."""
    snaps = db.execute(
        select(
            FunpayRubSnapshot.id,
            FunpayRubSnapshot.created_ts,
            FunpayRubSnapshot.created_at,
            FunpayRubSnapshot.offer_count,
        )
        .where(FunpayRubSnapshot.offer_count > 0)
        .order_by(FunpayRubSnapshot.created_ts.desc())
    ).all()
    if not snaps:
        return []

    agg_totals = {
        str(sid): int(total or 0)
        for sid, total in db.execute(
            select(FunpayRubAggregate.snapshot_id, func.sum(FunpayRubAggregate.offers))
            .where(FunpayRubAggregate.methodology_version == methodology_version)
            .group_by(FunpayRubAggregate.snapshot_id)
        ).all()
    }

    incomplete: list[tuple[str, float, str]] = []
    maybe_complete: list[tuple[str, float, str]] = []
    for sid, created_ts, created_at, offer_count in snaps:
        sid_str = str(sid)
        row = (sid_str, float(created_ts), str(created_at))
        if agg_totals.get(sid_str, 0) < int(offer_count or 0):
            incomplete.append(row)
        elif verify_groups:
            maybe_complete.append(row)

    if verify_groups and maybe_complete:
        for offset in range(0, len(maybe_complete), 100):
            chunk = maybe_complete[offset : offset + 100]
            chunk_ids = [row[0] for row in chunk]
            expected_map = _expected_group_counts_from_raw(db, chunk_ids)
            actual_map = _actual_group_counts_from_aggregates(db, chunk_ids, methodology_version)
            for row in chunk:
                expected = expected_map.get(row[0]) or {}
                if expected and actual_map.get(row[0]) != expected:
                    incomplete.append(row)
    return incomplete


def backfill_funpay_rub_aggregates(
    db: Session,
    *,
    batch_snapshots: int = 50,
    max_snapshots: int | None = None,
    methodology_version: str = FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
) -> dict[str, Any]:
    """Идемпотентный пакетный пересчёт пред-агрегатов для отсутствующих и неполных снимков без загрузки raw_json."""
    started = time.perf_counter()
    missing_snaps = _incomplete_snapshot_rows(db, methodology_version)
    if max_snapshots is not None:
        missing_snaps = missing_snaps[:max_snapshots]

    if not missing_snaps:
        return {
            "methodology_version": methodology_version,
            "snapshots_processed": 0,
            "aggregates_written": 0,
            "remaining_snapshots": 0,
            "duration_seconds": round(time.perf_counter() - started, 3),
        }

    total_written = 0
    processed = 0
    step = max(1, int(batch_snapshots))

    for offset in range(0, len(missing_snaps), step):
        chunk = missing_snaps[offset : offset + step]
        snap_meta = {row[0]: (float(row[1]), str(row[2])) for row in chunk}
        snap_ids = list(snap_meta.keys())

        offer_rows = db.execute(
            select(
                FunpayRubOffer.snapshot_id,
                FunpayRubOffer.offer_id,
                FunpayRubOffer.league,
                FunpayRubOffer.league_id,
                FunpayRubOffer.currency_name,
                FunpayRubOffer.side_id,
                FunpayRubOffer.trade_item_id,
                FunpayRubOffer.seller_id,
                FunpayRubOffer.seller_name,
                FunpayRubOffer.seller_online,
                FunpayRubOffer.stock,
                FunpayRubOffer.rub_per_unit,
            ).where(FunpayRubOffer.snapshot_id.in_(snap_ids))
        ).mappings().all()

        by_snap: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in offer_rows:
            by_snap[str(row["snapshot_id"])].append(dict(row))

        to_insert: list[dict[str, Any]] = []
        for snap_id in snap_ids:
            created_ts, created_at = snap_meta[snap_id]
            snap_offers = by_snap.get(snap_id) or []
            if not snap_offers:
                continue
            to_insert.extend(
                _build_aggregate_mappings(
                    snap_id,
                    created_ts,
                    created_at,
                    snap_offers,
                    methodology_version=methodology_version,
                )
            )
            processed += 1

        if to_insert:
            # Идемпотентная замена для этого батча снимков на случай частичного повтора.
            db.execute(
                delete(FunpayRubAggregate).where(
                    FunpayRubAggregate.snapshot_id.in_(snap_ids),
                    FunpayRubAggregate.methodology_version == methodology_version,
                )
            )
            db.execute(insert(FunpayRubAggregate), to_insert)
            total_written += len(to_insert)
        db.commit()

    remaining = len(_incomplete_snapshot_rows(db, methodology_version))
    return {
        "methodology_version": methodology_version,
        "snapshots_processed": processed,
        "aggregates_written": total_written,
        "remaining_snapshots": remaining,
        "duration_seconds": round(time.perf_counter() - started, 3),
    }


def compact_funpay_rub_offers(
    db: Session,
    *,
    retain_days: int = 7,
    now_ts: float | None = None,
    methodology_version: str = FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
) -> dict[str, Any]:
    """Безопасная очистка старых сырых офферов только после погрупповой сверки полноты пред-агрегатов."""
    started = time.perf_counter()
    cutoff_ts = (time.time() if now_ts is None else now_ts) - max(1, retain_days) * 86400
    latest = latest_funpay_rub_snapshot(db)
    latest_id = latest.id if latest else None

    raw_snap_subq = select(FunpayRubOffer.snapshot_id).distinct()
    candidate_stmt = select(FunpayRubSnapshot.id).where(
        FunpayRubSnapshot.created_ts < cutoff_ts,
        FunpayRubSnapshot.id.in_(raw_snap_subq),
    )
    if latest_id:
        candidate_stmt = candidate_stmt.where(FunpayRubSnapshot.id != latest_id)

    candidate_ids = [str(sid) for sid in db.scalars(candidate_stmt).all()]
    if not candidate_ids:
        return {
            "retain_days": retain_days,
            "snapshots_pruned": 0,
            "snapshots_skipped_incomplete": 0,
            "offers_deleted": 0,
            "duration_seconds": round(time.perf_counter() - started, 3),
        }

    verified_ids: list[str] = []
    skipped_incomplete = 0
    for offset in range(0, len(candidate_ids), 50):
        chunk = candidate_ids[offset : offset + 50]
        raw_groups = _expected_group_counts_from_raw(db, chunk)
        agg_groups = _actual_group_counts_from_aggregates(db, chunk, methodology_version)
        for sid in chunk:
            expected = raw_groups.get(sid) or {}
            actual = agg_groups.get(sid) or {}
            # Удаляем сырьё только при точном совпадении всех пар (league, currency_key) и числа офферов.
            if expected and actual == expected:
                verified_ids.append(sid)
            else:
                skipped_incomplete += 1

    deleted_total = 0
    for offset in range(0, len(verified_ids), 100):
        chunk = verified_ids[offset : offset + 100]
        res = db.execute(delete(FunpayRubOffer).where(FunpayRubOffer.snapshot_id.in_(chunk)))
        deleted_total += int(res.rowcount or 0)
        db.commit()

    return {
        "retain_days": retain_days,
        "snapshots_pruned": len(verified_ids),
        "snapshots_skipped_incomplete": skipped_incomplete,
        "offers_deleted": deleted_total,
        "duration_seconds": round(time.perf_counter() - started, 3),
    }


async def collect_funpay_rub_snapshot(db: Session) -> FunpayRubSnapshot:
    html = await fetch_funpay_chips_html()
    parsed = await asyncio.to_thread(parse_funpay_chips_html, html)
    if not parsed.get("offers"):
        raise RuntimeError("FunPay RUB snapshot returned no parseable ruble offers")
    return save_funpay_rub_snapshot(db, parsed)


def _save_and_build_summary_sync(
    parsed: dict[str, Any],
    *,
    league: str,
    target_currency: str,
    history_days: int,
    started_ts: float,
) -> dict[str, Any]:
    backfill_info = None
    with get_session() as db:
        snapshot = save_funpay_rub_snapshot(db, parsed)
        snap_aggs = _snapshot_aggregates(db, snapshot)
        matched_focus = [
            agg
            for agg in snap_aggs
            if _funpay_league_matches(agg.get("league"), league)
            and str(agg.get("currency_key") or agg.get("trade_item_id") or "") == target_currency
        ]
        matched_focus.sort(key=lambda item: int(item.get("offers") or 0), reverse=True)
        focus = matched_focus[0] if matched_focus else None

        change_24h_pct = None
        if focus is not None:
            league_key = funpay_league_key(league)
            prev_24h_stmt = (
                select(FunpayRubAggregate.market_price)
                .where(
                    FunpayRubAggregate.methodology_version == FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
                    FunpayRubAggregate.currency_key == target_currency,
                    FunpayRubAggregate.created_ts <= float(snapshot.created_ts) - 86400,
                )
                .order_by(FunpayRubAggregate.created_ts.desc())
                .limit(1)
            )
            if league_key:
                prev_24h_stmt = prev_24h_stmt.where(FunpayRubAggregate.league_key == league_key)
            prev_price = db.scalar(prev_24h_stmt)
            change_24h_pct = _percent_change(focus.get("market_price"), prev_price)

        # Постепенно и безопасно добираем пред-агрегаты для старых снимков малыми порциями
        # (новые сначала), не задерживая HTTP-запросы и не требуя ручного запуска backfill.
        try:
            backfill_info = backfill_funpay_rub_aggregates(
                db,
                batch_snapshots=BACKGROUND_BACKFILL_BATCH,
                max_snapshots=BACKGROUND_BACKFILL_BATCH,
            )
        except Exception:
            db.rollback()

    return {
        "ok": True,
        "created_ts": started_ts,
        "league": league,
        "target_currency": target_currency,
        "source": "funpay-public-html",
        "source_url": snapshot.source_url,
        "snapshot": {
            "id": snapshot.id,
            "created_at": snapshot.created_at,
            "created_ts": snapshot.created_ts,
            "offer_count": snapshot.offer_count,
            "mapped_offer_count": snapshot.mapped_offer_count,
        },
        "backfill": backfill_info,
        "focus": {
            "market_price": focus.get("market_price"),
            "online_reference_price": focus.get("online_reference_price"),
            "best": focus.get("best"),
            "low_market_offers": focus.get("low_market_offers"),
            "low_market_stock": focus.get("low_market_stock"),
            "ignored_high_offers": focus.get("ignored_high_offers"),
            "offers": focus.get("offers"),
            "seller_count": focus.get("seller_count"),
            "online_sellers": focus.get("online_sellers"),
            "online_low_sellers": focus.get("online_low_sellers"),
            "change_24h_pct": change_24h_pct,
        }
        if focus
        else None,
        "duration_seconds": round(time.time() - started_ts, 3),
    }


async def collect_funpay_rub_market_snapshot(
    *,
    league: str,
    target_currency: str = "divine",
    history_days: int = 7,
) -> dict[str, Any]:
    started_ts = time.time()
    html = await fetch_funpay_chips_html()
    parsed = await asyncio.to_thread(parse_funpay_chips_html, html)
    if not parsed.get("offers"):
        raise RuntimeError("FunPay RUB snapshot returned no parseable ruble offers")
    return await asyncio.to_thread(
        _save_and_build_summary_sync,
        parsed,
        league=league,
        target_currency=target_currency,
        history_days=history_days,
        started_ts=started_ts,
    )


async def run_funpay_rub_snapshot_loop(
    *,
    league: str,
    target_currency: str = "divine",
    interval_minutes: float = DEFAULT_INTERVAL_MINUTES,
    early_interval_minutes: float = DEFAULT_EARLY_INTERVAL_MINUTES,
    early_days: float = DEFAULT_EARLY_DAYS,
    league_start_ts: float | None = None,
    max_cycles: int | None = None,
    on_summary: Callable[[dict[str, Any]], None] | None = None,
) -> None:
    cycles = 0
    while max_cycles is None or cycles < max_cycles:
        cycle_started = time.time()
        try:
            summary = await collect_funpay_rub_market_snapshot(
                league=league,
                target_currency=target_currency,
            )
        except Exception as exc:
            summary = {
                "ok": False,
                "created_ts": cycle_started,
                "league": league,
                "target_currency": target_currency,
                "error": str(exc),
            }
        cycles += 1
        if on_summary:
            on_summary(summary)
        if max_cycles is not None and cycles >= max_cycles:
            break
        interval_seconds = market_snapshot_interval_seconds(
            now_ts=time.time(),
            league_start_ts=league_start_ts,
            early_days=early_days,
            early_interval_minutes=early_interval_minutes,
            interval_minutes=interval_minutes,
        )
        await asyncio.sleep(max(0.0, interval_seconds - (time.time() - cycle_started)))


def latest_funpay_rub_snapshot(db: Session) -> FunpayRubSnapshot | None:
    return db.scalars(
        select(FunpayRubSnapshot)
        .where(FunpayRubSnapshot.offer_count > 0)
        .order_by(FunpayRubSnapshot.created_ts.desc())
    ).first()


async def ensure_funpay_rub_snapshot(
    db: Session,
    *,
    refresh: bool = False,
) -> tuple[FunpayRubSnapshot | None, bool]:
    latest = latest_funpay_rub_snapshot(db)
    if latest:
        return latest, True
    return None, False


def _percent_change(current: float | None, previous: float | None) -> float | None:
    if current is None or previous is None or previous <= 0:
        return None
    return ((current - previous) / previous) * 100.0


def _aggregate_to_point(row: FunpayRubAggregate) -> dict[str, Any]:
    return {
        "snapshot_id": row.snapshot_id,
        "created_ts": row.created_ts,
        "created_at": row.created_at,
        "league": row.league,
        "league_key": row.league_key,
        "league_id": row.league_id,
        "side_id": row.side_id,
        "trade_item_id": row.trade_item_id,
        "currency_key": row.currency_key,
        "currency_name": row.currency_name,
        "market_price": row.market_price,
        "online_reference_price": row.online_reference_price,
        "best": row.best,
        "p10": row.p10,
        "median": row.median,
        "trimmed_median": row.trimmed_median,
        "low_market_ceiling": row.low_market_ceiling,
        "low_market_offers": row.low_market_offers,
        "low_market_sellers": row.low_market_sellers,
        "online_low_sellers": row.online_low_sellers,
        "low_market_stock": row.low_market_stock,
        "ignored_high_offers": row.ignored_high_offers,
        "ignored_high_stock": row.ignored_high_stock,
        "offers": row.offers,
        "seller_count": row.seller_count,
        "online_sellers": row.online_sellers,
        "listed_stock": row.listed_stock,
        "thin_market": bool(row.thin_market),
        "price_basis": row.price_basis,
    }


def _offers_for_snapshot(db: Session, snapshot_id: str, *, league: str | None = None) -> list[FunpayRubOffer]:
    stmt = select(FunpayRubOffer).where(FunpayRubOffer.snapshot_id == snapshot_id)
    offers = list(db.scalars(stmt).all())
    if not league:
        return offers
    return [offer for offer in offers if _funpay_league_matches(offer.league, league)]


def _snapshot_aggregates(
    db: Session,
    snapshot: FunpayRubSnapshot,
    *,
    methodology_version: str = FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
) -> list[dict[str, Any]]:
    rows = list(
        db.scalars(
            select(FunpayRubAggregate).where(
                FunpayRubAggregate.snapshot_id == snapshot.id,
                FunpayRubAggregate.methodology_version == methodology_version,
            )
        ).all()
    )
    if rows:
        return [_aggregate_to_point(row) for row in rows]

    # Запасной путь, если снимок в БД ещё без v2-агрегатов (например, до backfill или в тесте).
    raw_offers = _offers_for_snapshot(db, snapshot.id)
    if not raw_offers:
        return []
    mappings = _build_aggregate_mappings(
        snapshot.id,
        float(snapshot.created_ts or 0.0),
        str(snapshot.created_at or ""),
        raw_offers,
        methodology_version=methodology_version,
    )
    return [{**item, "thin_market": bool(item.get("thin_market"))} for item in mappings]


def _history_points_from_raw(
    db: Session,
    *,
    league: str,
    trade_item_id: str,
    since_ts: float,
    limit: int = 0,
    snapshot_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(
            FunpayRubSnapshot.id,
            FunpayRubSnapshot.created_ts,
            FunpayRubSnapshot.created_at,
            FunpayRubOffer.offer_id,
            FunpayRubOffer.league,
            FunpayRubOffer.league_id,
            FunpayRubOffer.side_id,
            FunpayRubOffer.trade_item_id,
            FunpayRubOffer.currency_name,
            FunpayRubOffer.seller_id,
            FunpayRubOffer.seller_name,
            FunpayRubOffer.seller_online,
            FunpayRubOffer.stock,
            FunpayRubOffer.rub_per_unit,
        )
        .join(FunpayRubOffer, FunpayRubOffer.snapshot_id == FunpayRubSnapshot.id)
        .where(
            FunpayRubSnapshot.created_ts >= since_ts,
            FunpayRubOffer.trade_item_id == trade_item_id,
        )
        .order_by(FunpayRubSnapshot.created_ts.asc())
    )
    if snapshot_ids is not None:
        if not snapshot_ids:
            return []
        stmt = stmt.where(FunpayRubSnapshot.id.in_(snapshot_ids))
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for row in db.execute(stmt).mappings().all():
        if not _funpay_league_matches(row["league"], league):
            continue
        key = (str(row["id"]), str(row["league"]))
        item = grouped.setdefault(
            key,
            {
                "snapshot_id": row["id"],
                "created_ts": float(row["created_ts"]),
                "created_at": row["created_at"],
                "league": row["league"],
                "offers": [],
            },
        )
        item["offers"].append(dict(row))

    points = []
    for item in grouped.values():
        if _is_prelaunch_placeholder(item["league"], item["created_ts"], len(item["offers"])):
            continue
        stats = aggregate_funpay_offers(item["offers"])
        if not stats:
            continue
        points.append(
            {
                "snapshot_id": item["snapshot_id"],
                "created_ts": item["created_ts"],
                "created_at": item["created_at"],
                "league": item["league"],
                "market_price": stats["market_price"],
                "online_reference_price": stats["online_reference_price"],
                "median": stats["median"],
                "trimmed_median": stats["trimmed_median"],
                "best": stats["best"],
                "offers": stats["offers"],
                "low_market_offers": stats["low_market_offers"],
                "low_market_stock": stats["low_market_stock"],
                "ignored_high_offers": stats["ignored_high_offers"],
                "seller_count": stats["seller_count"],
                "online_sellers": stats["online_sellers"],
                "online_low_sellers": stats["online_low_sellers"],
                "listed_stock": stats["listed_stock"],
                "thin_market": stats["thin_market"],
            }
        )
    points.sort(key=lambda pt: float(pt.get("created_ts") or 0))
    return points[-limit:] if limit > 0 else points


def _history_points(
    db: Session,
    *,
    league: str,
    trade_item_id: str,
    since_ts: float,
    limit: int = 0,
) -> list[dict[str, Any]]:
    league_key = funpay_league_key(league)
    stmt = (
        select(FunpayRubAggregate)
        .where(
            FunpayRubAggregate.methodology_version == FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
            FunpayRubAggregate.currency_key == trade_item_id,
            FunpayRubAggregate.created_ts >= since_ts,
        )
        .order_by(FunpayRubAggregate.created_ts.asc())
    )
    if league_key:
        stmt = stmt.where(FunpayRubAggregate.league_key == league_key)

    agg_rows = list(db.scalars(stmt).all())
    deduped: dict[str, dict[str, Any]] = {}
    for row in agg_rows:
        if _is_prelaunch_placeholder(row.league, float(row.created_ts or 0), int(row.offers or 0)):
            continue
        pt = _aggregate_to_point(row)
        sid = str(pt["snapshot_id"])
        prev = deduped.get(sid)
        if not prev or int(pt.get("offers") or 0) > int(prev.get("offers") or 0):
            deduped[sid] = pt

    # Ограниченный добор из сырых офферов только если пред-агрегатов пока мало (< MAX_RAW_FALLBACK_SNAPSHOTS):
    # никогда не сканируем сотни/тысячи старых raw-снимков во время живого HTTP-запроса
    # (остальные старые снимки добираются фоново малыми порциями в _save_and_build_summary_sync / CLI backfill).
    raw_budget = MAX_RAW_FALLBACK_SNAPSHOTS - len(deduped)
    if raw_budget > 0:
        complete_snap_subq = (
            select(FunpayRubAggregate.snapshot_id)
            .join(FunpayRubSnapshot, FunpayRubSnapshot.id == FunpayRubAggregate.snapshot_id)
            .where(FunpayRubAggregate.methodology_version == FUNPAY_AGGREGATE_METHODOLOGY_VERSION)
            .group_by(FunpayRubAggregate.snapshot_id, FunpayRubSnapshot.offer_count)
            .having(func.sum(FunpayRubAggregate.offers) >= FunpayRubSnapshot.offer_count)
        )
        missing_snap_ids = [
            str(sid)
            for sid in db.scalars(
                select(FunpayRubSnapshot.id)
                .where(
                    FunpayRubSnapshot.offer_count > 0,
                    FunpayRubSnapshot.created_ts >= since_ts,
                    FunpayRubSnapshot.id.notin_(complete_snap_subq),
                )
                .order_by(FunpayRubSnapshot.created_ts.desc())
                .limit(raw_budget)
            ).all()
        ]
        if missing_snap_ids:
            raw_points = _history_points_from_raw(
                db,
                league=league,
                trade_item_id=trade_item_id,
                since_ts=since_ts,
                limit=0,
                snapshot_ids=missing_snap_ids,
            )
            for pt in raw_points:
                sid = str(pt["snapshot_id"])
                prev = deduped.get(sid)
                if not prev or int(pt.get("offers") or 0) > int(prev.get("offers") or 0):
                    deduped[sid] = pt

    ordered = sorted(deduped.values(), key=lambda pt: float(pt.get("created_ts") or 0))
    return ordered[-limit:] if limit > 0 else ordered


def _cross_league_history_points(
    db: Session,
    *,
    trade_item_id: str,
) -> dict[str, list[dict[str, Any]]]:
    """Загружает компактную пред-агрегированную историю по всем лигам FunPay для справочной сезонности."""
    rows = db.execute(
        select(
            FunpayRubAggregate.snapshot_id,
            FunpayRubAggregate.league,
            FunpayRubAggregate.league_key,
            FunpayRubAggregate.created_ts,
            FunpayRubAggregate.market_price,
            FunpayRubAggregate.offers,
        )
        .where(
            FunpayRubAggregate.methodology_version == FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
            FunpayRubAggregate.currency_key == trade_item_id,
        )
        .order_by(FunpayRubAggregate.created_ts.asc())
    ).all()
    if not rows:
        return {}
    by_league: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for snapshot_id, league, league_key, created_ts, market_price, offers in rows:
        offers_int = int(offers or 0)
        ts_float = float(created_ts or 0)
        if _is_prelaunch_placeholder(league, ts_float, offers_int):
            continue
        lkey = str(league_key or league)
        sid = str(snapshot_id)
        prev = by_league[lkey].get(sid)
        if not prev or offers_int > int(prev.get("offers") or 0):
            by_league[lkey][sid] = {
                "snapshot_id": sid,
                "created_ts": ts_float,
                "market_price": float(market_price),
                "offers": offers_int,
            }
    return {
        lkey: sorted(snap_map.values(), key=lambda pt: float(pt.get("created_ts") or 0))
        for lkey, snap_map in by_league.items()
        if len(snap_map) >= 2
    }


def _in_game_currency_reference(
    db: Session,
    *,
    league: str,
    trade_item_id: str,
) -> dict[str, Any] | None:
    """Отдельная справка по внутриигровому курсу из market_history (не смешивается с ₽)."""
    quote = "exalted" if trade_item_id == "divine" else "divine"
    rows = db.execute(
        select(MarketHistory.timestamp, MarketHistory.price, MarketHistory.change, MarketHistory.granularity)
        .where(
            MarketHistory.league == league,
            MarketHistory.category == "Currency",
            MarketHistory.item_id == trade_item_id,
            MarketHistory.target == quote,
            MarketHistory.price.is_not(None),
            MarketHistory.price > 0,
        )
        .order_by(MarketHistory.timestamp.asc())
    ).all()
    if not rows:
        return None
    latest_ts, latest_price, latest_change, _ = rows[-1]
    prev_24h = next((r[1] for r in reversed(rows) if float(r[0]) <= float(latest_ts) - 86400), None)
    prev_7d = next((r[1] for r in reversed(rows) if float(r[0]) <= float(latest_ts) - 7 * 86400), None)
    return {
        "league": league,
        "item_id": trade_item_id,
        "quote_currency": quote,
        "price": round(float(latest_price), 4),
        "change_24h_pct": round(_percent_change(float(latest_price), float(prev_24h)), 2)
        if prev_24h
        else (round(float(latest_change), 2) if latest_change is not None else None),
        "change_7d_pct": round(_percent_change(float(latest_price), float(prev_7d)), 2) if prev_7d else None,
        "updated_at": datetime.fromtimestamp(float(latest_ts), tz=timezone.utc).isoformat(),
        "points": len(rows),
    }


def _point_before(points: list[dict[str, Any]], current_ts: float, hours: float) -> dict[str, Any] | None:
    cutoff = current_ts - hours * 3600
    candidates = [point for point in points if float(point.get("created_ts") or 0) <= cutoff]
    return candidates[-1] if candidates else None


def _row_changes(row: dict[str, Any], history: list[dict[str, Any]]) -> dict[str, Any]:
    current_ts = float(row.get("created_ts") or 0)
    previous = history[-2] if len(history) >= 2 else None
    previous_24h = _point_before(history, current_ts, 24)
    previous_7d = _point_before(history, current_ts, 24 * 7)
    current_price = row.get("market_price") or row.get("trimmed_median") or row.get("median")
    return {
        "change_last_pct": _percent_change(
            current_price,
            (previous.get("market_price") or previous.get("trimmed_median") or previous.get("median")) if previous else None,
        ),
        "change_24h_pct": _percent_change(
            current_price,
            (previous_24h.get("market_price") or previous_24h.get("trimmed_median") or previous_24h.get("median"))
            if previous_24h
            else None,
        ),
        "change_7d_pct": _percent_change(
            current_price,
            (previous_7d.get("market_price") or previous_7d.get("trimmed_median") or previous_7d.get("median"))
            if previous_7d
            else None,
        ),
        "listed_stock_delta_last": (
            row.get("listed_stock") - previous.get("listed_stock")
            if previous and row.get("listed_stock") is not None and previous.get("listed_stock") is not None
            else None
        ),
        "offers_delta_last": (
            row.get("offers") - previous.get("offers")
            if previous and row.get("offers") is not None and previous.get("offers") is not None
            else None
        ),
    }


def _hourly_history(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return hourly_history(points)


def _funpay_league_summary_from_aggregates(
    aggregates: list[dict[str, Any]],
    requested_league: str,
) -> dict[str, Any]:
    requested_key = funpay_league_key(requested_league)
    options: dict[tuple[str, str], dict[str, Any]] = {}
    for agg in aggregates:
        key = (str(agg.get("league_id") or ""), str(agg.get("league") or ""))
        item = options.setdefault(
            key,
            {
                "league": agg.get("league"),
                "league_id": agg.get("league_id"),
                "key": agg.get("league_key") or funpay_league_key(agg.get("league")),
                "offer_count": 0,
            },
        )
        item["offer_count"] += int(agg.get("offers") or 0)
    available = sorted(options.values(), key=lambda item: (item.get("league") or "", item.get("league_id") or ""))
    matched = [item for item in available if item.get("key") == requested_key]
    return {
        "requested": requested_league,
        "key": requested_key,
        "matched": bool(matched),
        "matched_leagues": matched,
        "available_leagues": available,
    }


def build_funpay_rub_context(
    db: Session,
    snapshot: FunpayRubSnapshot,
    *,
    league: str,
    target_currency: str = "divine",
    cached: bool = False,
    history_days: int = 30,
) -> dict[str, Any]:
    all_snapshot_aggs = _snapshot_aggregates(db, snapshot)
    league_summary = _funpay_league_summary_from_aggregates(all_snapshot_aggs, league)
    matched_aggs = [agg for agg in all_snapshot_aggs if _funpay_league_matches(agg.get("league"), league)]

    # При наличии нескольких серверов с одинаковым ключом оставляем самый ликвидный по валюте.
    deduped_rows: dict[str, dict[str, Any]] = {}
    for agg in matched_aggs:
        ckey = str(agg.get("currency_key") or agg.get("trade_item_id") or f"funpay-side-{agg.get('side_id')}")
        prev = deduped_rows.get(ckey)
        if not prev or int(agg.get("offers") or 0) > int(prev.get("offers") or 0):
            deduped_rows[ckey] = dict(agg)

    now_snap_ts = float(snapshot.created_ts or time.time())
    chart_since_ts = 0.0 if history_days <= 0 else now_snap_ts - max(1, history_days) * 86400

    rows: list[dict[str, Any]] = []
    full_focus_history: list[dict[str, Any]] = []
    focus_history: list[dict[str, Any]] = []
    focus_hourly_history: list[dict[str, Any]] = []

    for currency_key, agg in deduped_rows.items():
        history: list[dict[str, Any]] = []
        if currency_key == target_currency:
            # Один быстрый запрос по пред-агрегатам за всю историю для честной динамики,
            # а для графика отрезаем выбранное окно history_days.
            full_focus_history = _history_points(
                db,
                league=league,
                trade_item_id=currency_key,
                since_ts=0.0,
                limit=0,
            )
            history = [
                pt for pt in full_focus_history if float(pt.get("created_ts") or 0) >= chart_since_ts
            ]
            focus_history = history
            focus_hourly_history = _hourly_history(history)

        row = {
            **agg,
            "created_ts": snapshot.created_ts,
            "created_at": snapshot.created_at,
        }
        row.update(_row_changes(row, full_focus_history if currency_key == target_currency else history))
        rows.append(row)

    rows.sort(
        key=lambda item: (
            PRIMARY_TRADE_IDS.index(item["trade_item_id"])
            if item.get("trade_item_id") in PRIMARY_TRADE_IDS
            else len(PRIMARY_TRADE_IDS),
            -(int(item.get("offers") or 0)),
            item.get("currency_name") or "",
        )
    )
    by_id = {row.get("trade_item_id"): row for row in rows if row.get("trade_item_id")}
    focus = by_id.get(target_currency)

    full_hourly = _hourly_history(full_focus_history)
    cross_league_series = _cross_league_history_points(db, trade_item_id=target_currency)
    in_game_ref = _in_game_currency_reference(db, league=league, trade_item_id=target_currency)
    dynamics = build_funpay_dynamics_analytics(
        full_focus_history,
        current_price=(focus.get("market_price") if focus else None),
        cross_league_series=cross_league_series,
        in_game_reference=in_game_ref,
    )
    calendar = build_funpay_calendar_recommendations(full_hourly or focus_hourly_history)

    available_currencies = [
        {
            "id": row["trade_item_id"],
            "name": row.get("currency_name") or row["trade_item_id"],
            "market_price": row.get("market_price"),
            "online_reference_price": row.get("online_reference_price"),
            "offers": row.get("offers") or 0,
            "online_sellers": row.get("online_sellers") or 0,
        }
        for row in rows
        if row.get("trade_item_id")
    ]

    freshness_seconds = max(0.0, time.time() - now_snap_ts)
    return {
        "schema_version": FUNPAY_CONTEXT_SCHEMA_VERSION,
        "methodology_version": FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
        "source": "funpay-public-html",
        "source_url": snapshot.source_url,
        "cached": cached,
        "league": league,
        "funpay_league": league_summary,
        "target_currency": target_currency,
        "history_days": history_days,
        "data_freshness_seconds": round(freshness_seconds, 1),
        "snapshot": {
            "id": snapshot.id,
            "created_at": snapshot.created_at,
            "created_ts": snapshot.created_ts,
            "offer_count": snapshot.offer_count,
            "mapped_offer_count": snapshot.mapped_offer_count,
        },
        "available_currencies": available_currencies,
        "rows": rows,
        "by_currency": by_id,
        "focus": focus,
        "focus_history": focus_history,
        "focus_hourly_history": focus_hourly_history,
        "calendar_recommendations": calendar,
        "dynamics": dynamics,
        "flow_note": "stock_and_offer_deltas_are_listing_proxies_not_confirmed_sales",
    }


async def load_funpay_rub_context(
    db: Session,
    *,
    league: str,
    target_currency: str = "divine",
    refresh: bool = False,
    history_days: int = 30,
) -> dict[str, Any]:
    snapshot, cached = await ensure_funpay_rub_snapshot(db, refresh=refresh)
    if not snapshot:
        return {
            "schema_version": FUNPAY_CONTEXT_SCHEMA_VERSION,
            "methodology_version": FUNPAY_AGGREGATE_METHODOLOGY_VERSION,
            "source": "funpay-public-html",
            "source_url": FUNPAY_POE2_CHIPS_URL,
            "cached": False,
            "league": league,
            "funpay_league": {
                "requested": league,
                "key": funpay_league_key(league),
                "matched": False,
                "matched_leagues": [],
                "available_leagues": [],
            },
            "target_currency": target_currency,
            "history_days": history_days,
            "data_freshness_seconds": None,
            "snapshot": None,
            "available_currencies": [],
            "rows": [],
            "by_currency": {},
            "focus": None,
            "focus_history": [],
            "focus_hourly_history": [],
            "calendar_recommendations": build_funpay_calendar_recommendations([]),
            "dynamics": build_funpay_dynamics_analytics([]),
            "flow_note": "stock_and_offer_deltas_are_listing_proxies_not_confirmed_sales",
        }
    return build_funpay_rub_context(
        db,
        snapshot,
        league=league,
        target_currency=target_currency,
        cached=cached,
        history_days=history_days,
    )
