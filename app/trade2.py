from __future__ import annotations

from app.trade.cache import SQLiteCacheManager
from app.trade.history import (
    log_market_history,
    read_item_history as _read_history_item,
    read_latest_rates as _read_history_latest_rates,
    read_market_history,
)
from app.trade.rate_limit import Trade2RateLimitWaitError, trade2_rate_limit_delay, trade2_rate_limited_request

import asyncio
import hashlib
import json
import math
import re
import statistics
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin

import httpx
from bs4 import BeautifulSoup

from app.config import BASE_URL, DATA_DIR, DEFAULT_RATE_LIMIT_DELAY, ICONS_DIR, USER_AGENT
from app.http_client import outbound_httpx_client
from app.item_parser import parse_item_text
from app.profitability import enrich_trade_advice, execution_quality, rank_opportunities
from app.recipes import analyze_recipes, filter_dominated_emotion_paths

TRADE2_BASE = "https://www.pathofexile.com/api/trade2"
TRADE2_RU_BASE = "https://ru.pathofexile.com/api/trade2"
TRADE2_FAILOVER_RESPONSE_METHODS = ("GET", "HEAD", "OPTIONS", "POST")
TRADE2_PROXY_GROUP = "poe2"
ITEM_BASE_MARKET_TRADE2_BASE = TRADE2_BASE
POE2DB_BASE = "https://poe2db.tw"
POE2DB_RU_BASE = "https://poe2db.tw/ru"
POE_SITE_BASE = "https://www.pathofexile.com"
HISTORY_PATH = DATA_DIR / "trade_rate_history.jsonl"
TRADE_STATIC_CACHE_TTL = 3600
TRADE_STATIC_CACHE: dict[str, Any] = {"created_ts": 0.0, "data": None}
TRADE_STATIC_LOCK = asyncio.Lock()
TRADE_LEAGUES_CACHE_TTL = 60
TRADE_LEAGUES_CACHE: dict[str, Any] = {"created_ts": 0.0, "data": None}
TRADE_LEAGUES_LOCK = asyncio.Lock()
SELLER_LOTS_CACHE_TTL = 900
SELLER_LOTS_FETCH_LIMIT = 200
SELLER_MARKET_CACHE_TTL = 600
SELLER_MARKET_FETCH_LIMIT = 60
SELLER_MARKET_MIN_COMPARABLES = 3
SELLER_MARKET_MAX_STAT_FILTERS = 12
SELLER_MARKET_PROFILE_MAX_STATS = 24
SELLER_SNAPSHOT_TIMEOUT = 30
SELLER_CURRENCY_RATES_TIMEOUT = 20
SELLER_MARKET_PER_LOT_TIMEOUT = 20
SELLER_ANALYSIS_BUDGET = 70
TRADE2_MAX_RETRY_AFTER_WAIT_SECONDS = 8
SELLER_LOTS_CACHE: dict[tuple[str, str, str], dict[str, Any]] = {}
SELLER_MARKET_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


def _poe2_httpx_client(**kwargs: Any):
    return outbound_httpx_client(
        proxy_group=TRADE2_PROXY_GROUP,
        failover_response_methods=TRADE2_FAILOVER_RESPONSE_METHODS,
        failover_on_rate_limit=True,
        **kwargs,
    )


def _trade2_route_key(client: Any):
    return lambda: getattr(client, "proxy_url", "") or "direct"


INSTANT_BUYOUT_PRICE_TYPES = {"~price", "~b/o"}
ITEM_BASES_CACHE_TTL = 3600
ITEM_BASE_CATALOG_SCHEMA_VERSION = "poe2-item-base-catalog/v1"
ITEM_BASE_CATALOG_PATH = DATA_DIR / "item_base_catalog.json"
ITEM_BASE_CATALOG_LIMIT = 2000
ITEM_BASE_ICON_DIR = ICONS_DIR / "item-bases"
ITEM_BASE_BUNDLED_CATALOG_PATH = Path(__file__).resolve().parent / "resources" / "item_base_catalog_seed.json"
ITEM_BASE_BUNDLED_ICON_DIR = Path(__file__).resolve().parent / "web" / "static" / "item-base-icons"
ITEM_BASE_MARKET_CATEGORY = "ItemBases"
ITEM_BASE_MARKET_CACHE_TTL = 900
ITEM_BASE_MARKET_FETCH_LIMIT = 100
ITEM_BASE_MARKET_DEFAULT_STATUS = "securable"
ITEM_BASE_MARKET_DEFAULT_SAMPLE_LIMIT = 100
ITEM_BASE_MARKET_ROUGH_SAMPLE_LIMIT = 10
ITEM_BASE_MARKET_ROUGH_REQUEST_TIMEOUT = 30
ITEM_BASE_MARKET_FAILURE_COOLDOWN = 15 * 60
ITEM_BASE_MARKET_MIN_GENERAL_LOTS = 1
ITEM_BASE_MARKET_MAX_SAMPLE_LIMIT = 500
ITEM_BASE_MARKET_JOB_TTL = 3600
ITEM_BASE_MARKET_STALE_JOB_SECONDS = 120
ITEM_BASE_MARKET_SCAN_CHECKPOINT_TTL = 30 * 24 * 60 * 60
ITEM_BASE_MARKET_SCAN_CHECKPOINT_VERSION = 1
ITEM_BASE_MARKET_OVERVIEW_FETCH_LIMIT = 80
ITEM_BASE_MARKET_EXACT_BASE_LIMIT = 12
ITEM_BASE_MARKET_MAX_BASES = ITEM_BASE_CATALOG_LIMIT
ITEM_BASE_MARKET_SCAN_LIMIT = ITEM_BASE_CATALOG_LIMIT
ITEM_BASE_MARKET_SCAN_BATCH_SIZE = 12
ITEM_BASE_MARKET_PRIORITY_SCAN_BATCH_SIZE = 60
ITEM_BASE_MARKET_FAST_SCAN_MAX_PRIORITY = 150
ITEM_BASE_MARKET_MIN_ILVL = 78
ITEM_BASE_MARKET_REFRESH_MIN_EXALTED = 10.0
MARKET_LISTING_MAX_AGE_DAYS = 14
MARKET_LISTING_MAX_AGE_SECONDS = MARKET_LISTING_MAX_AGE_DAYS * 24 * 60 * 60
MARKET_LISTING_HIGH_DEMAND_AGE_SECONDS = 60 * 60
MARKET_LISTING_HIGH_DEMAND_COUNT = 3
MARKET_LISTING_WEAK_ACTIVITY_FRESH_COUNT = 5
MARKET_LISTING_WEAK_ACTIVITY_MIN_OBSERVED = 6
MARKET_LISTING_WEAK_ACTIVITY_MIN_STALE = 5
ITEM_BASE_MARKET_RECENT_DEMAND_WINDOW_SECONDS = 24 * 60 * 60
ITEM_BASE_MARKET_RECENT_DEMAND_HISTORY_LIMIT = 200
ITEM_BASE_MARKET_PRIORITY_RECHECK_LIMIT = 4
ITEM_BASES_CACHE: dict[str, Any] = {"created_ts": 0.0, "data": None, "errors": []}
ITEM_BASES_LOCK = asyncio.Lock()
ITEM_BASE_MARKET_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}
ITEM_BASE_MARKET_JOBS: dict[tuple[Any, ...], dict[str, Any]] = {}
ITEM_BASE_MARKET_SCAN_CURSORS: dict[tuple[Any, ...], int] = {}
POE2DB_ITEM_BASE_CLASS_SLUGS = {
    "Amulets",
    "Belts",
    "Body_Armours",
    "Boots",
    "Bows",
    "Bucklers",
    "Claws",
    "Crossbows",
    "Daggers",
    "Flails",
    "Foci",
    "Gloves",
    "Helmets",
    "One_Hand_Axes",
    "One_Hand_Maces",
    "One_Hand_Swords",
    "Quarterstaves",
    "Quivers",
    "Rings",
    "Sceptres",
    "Shields",
    "Spears",
    "Staves",
    "Talismans",
    "Traps",
    "Two_Hand_Axes",
    "Two_Hand_Maces",
    "Two_Hand_Swords",
    "Wands",
}
ITEM_BASE_DISABLED_CLASS_KEYS = {
    "axe",
    "axes",
    "one hand axes",
    "two hand axes",
    "topor",
    "claw",
    "claws",
    "dagger",
    "daggers",
    "sword",
    "swords",
    "one hand swords",
    "two hand swords",
    "кастеты",
    "кинжалы",
    "когти",
    "мечи",
    "топоры",
}
ITEM_BASE_MARKET_PRIORITY_DEFAULT = 500
ITEM_BASE_MARKET_PRIORITY_BY_CLASS = {
    "ring": 10,
    "rings": 10,
    "boots": 20,
    "boot": 20,
    "amulet": 30,
    "amulets": 30,
    "helmet": 40,
    "helmets": 40,
    "body": 50,
    "body armour": 50,
    "body armours": 50,
    "gloves": 60,
    "glove": 60,
    "belt": 70,
    "belts": 70,
    "staff": 80,
    "staves": 80,
    "quarterstaff": 80,
    "bow": 90,
    "bows": 90,
    "quiver": 91,
    "quivers": 91,
    "crossbow": 100,
    "crossbows": 100,
    "wand": 110,
    "wands": 110,
    "focus": 111,
    "foci": 111,
    "sceptre": 120,
    "sceptres": 120,
    "talisman": 130,
    "talismans": 130,
    "mace": 140,
    "maces": 140,
    "shield": 141,
    "shields": 141,
    "spear": 150,
    "spears": 150,
    "flail": 250,
    "flails": 250,
}
ITEM_BASE_MARKET_PRIORITY_BY_TYPE = {
    "heavy belt": 1,
    "тяжелый ремень": 1,
    "тяжёлый ремень": 1,
    "gold ring": 5,
    "pearl ring": 5,
    "amethyst ring": 5,
    "ruby ring": 5,
    "sapphire ring": 5,
    "topaz ring": 5,
    "emerald ring": 5,
    "stellar amulet": 6,
    "solar amulet": 6,
    "gold amulet": 6,
}
CURRENCY_ID_ALIASES = {
    "alchemy": "alch",
    "orb-of-alchemy": "alch",
    "transmutation": "transmute",
    "orb-of-transmutation": "transmute",
    "augmentation": "aug",
    "orb-of-augmentation": "aug",
    "exalt": "exalted",
    "exalted-orb": "exalted",
    "div": "divine",
    "divine-orb": "divine",
    "regal-orb": "regal",
}

ITEM_BASE_FALLBACKS = [
    {"type": "Waxed Jacket", "type_ru": "Вощеная куртка", "category": "body-armour", "category_ru": "Нательная броня", "icon_key": "armour"},
    {"type": "Silk Robe", "type_ru": "Шелковая роба", "category": "body-armour", "category_ru": "Нательная броня", "icon_key": "robe"},
    {"type": "Votive Raiment", "type_ru": "Обетное одеяние", "category": "body-armour", "category_ru": "Нательная броня", "icon_key": "robe"},
    {"type": "Feathered Tiara", "type_ru": "Перьевая тиара", "category": "helmet", "category_ru": "Шлемы", "icon_key": "helmet"},
    {"type": "Hooded Mask", "type_ru": "Маска с капюшоном", "category": "helmet", "category_ru": "Шлемы", "icon_key": "helmet"},
    {"type": "Wrapped Sandals", "type_ru": "Обмотанные сандалии", "category": "boots", "category_ru": "Обувь", "icon_key": "boots"},
    {"type": "Rawhide Boots", "type_ru": "Сыромятные сапоги", "category": "boots", "category_ru": "Обувь", "icon_key": "boots"},
    {"type": "Gold Ring", "type_ru": "Золотое кольцо", "category": "ring", "category_ru": "Кольца", "icon_key": "ring"},
    {"type": "Sapphire Ring", "type_ru": "Сапфировое кольцо", "category": "ring", "category_ru": "Кольца", "icon_key": "ring"},
    {"type": "Ruby Ring", "type_ru": "Рубиновое кольцо", "category": "ring", "category_ru": "Кольца", "icon_key": "ring"},
    {"type": "Emerald Ring", "type_ru": "Изумрудное кольцо", "category": "ring", "category_ru": "Кольца", "icon_key": "ring"},
    {"type": "Gold Amulet", "type_ru": "Золотой амулет", "category": "amulet", "category_ru": "Амулеты", "icon_key": "amulet"},
    {"type": "Heavy Belt", "type_ru": "Тяжелый пояс", "category": "belt", "category_ru": "Пояса", "icon_key": "belt"},
    {"type": "Wide Belt", "type_ru": "Широкий пояс", "category": "belt", "category_ru": "Пояса", "icon_key": "belt"},
    {"type": "Quarterstaff", "type_ru": "Боевой посох", "category": "weapon", "category_ru": "Оружие", "icon_key": "staff"},
    {"type": "Volant Quarterstaff", "type_ru": "Летучий боевой посох", "category": "weapon", "category_ru": "Оружие", "icon_key": "staff"},
    {"type": "Sceptre", "type_ru": "Скипетр", "category": "weapon", "category_ru": "Оружие", "icon_key": "sceptre"},
    {"type": "Wand", "type_ru": "Жезл", "category": "weapon", "category_ru": "Оружие", "icon_key": "wand"},
    {"type": "Shortbow", "type_ru": "Короткий лук", "category": "weapon", "category_ru": "Оружие", "icon_key": "bow"},
    {"type": "Crossbow", "type_ru": "Арбалет", "category": "weapon", "category_ru": "Оружие", "icon_key": "crossbow"},
    {"type": "Focus", "type_ru": "Фокус", "category": "focus", "category_ru": "Фокусы", "icon_key": "focus"},
    {"type": "Buckler", "type_ru": "Баклер", "category": "shield", "category_ru": "Щиты", "icon_key": "shield"},
]

ITEM_BASE_RU = {str(item["type"]): str(item["type_ru"]) for item in ITEM_BASE_FALLBACKS}
ITEM_BASE_CATEGORY_RU = {
    "armour": "Броня",
    "body-armour": "Нательная броня",
    "body armour": "Нательная броня",
    "helmet": "Шлемы",
    "helmets": "Шлемы",
    "boots": "Обувь",
    "gloves": "Перчатки",
    "ring": "Кольца",
    "rings": "Кольца",
    "amulet": "Амулеты",
    "amulets": "Амулеты",
    "belt": "Пояса",
    "belts": "Пояса",
    "weapon": "Оружие",
    "weapons": "Оружие",
    "focus": "Фокусы",
    "focuses": "Фокусы",
    "shield": "Щиты",
    "shields": "Щиты",
    "fallback": "Резервный каталог",
}
ITEM_BASE_ICON_STYLES = {
    "armour": ("#60a5fa", "ARM"),
    "robe": ("#a78bfa", "ROB"),
    "helmet": ("#f59e0b", "HLM"),
    "boots": ("#22c55e", "BOT"),
    "ring": ("#facc15", "RNG"),
    "amulet": ("#fb7185", "AMU"),
    "belt": ("#c084fc", "BLT"),
    "staff": ("#38bdf8", "STF"),
    "sceptre": ("#f97316", "SCP"),
    "wand": ("#818cf8", "WND"),
    "bow": ("#34d399", "BOW"),
    "crossbow": ("#2dd4bf", "XBW"),
    "focus": ("#e879f9", "FOC"),
    "shield": ("#93c5fd", "SHD"),
    "base": ("#94a3b8", "BAS"),
}

COMPARABLE_STAT_TYPES = ("explicit", "fractured", "implicit", "rune", "desecrated")
IMPORTANT_STAT_RE = re.compile(
    r"spirit|дух|life|здоров|resistance|сопротив|speed|скорост|skill|умени|damage|урон|"
    r"attribute|атрибут|strength|dexterity|intelligence|сил|ловк|инт|energy shield|энергет|"
    r"evasion|уклон|armour|брон",
    re.IGNORECASE,
)

POE_NINJA_CATEGORY_TYPES = {
    "Currency": "Currency",
    "Fragments": "Fragments",
    "Forgemarks": "Forgemarks",
    "Verisium": "Verisium",
    "Abyss": "Abyss",
    "UncutGems": "UncutGems",
    "LineageSupportGems": "LineageSupportGems",
    "Essences": "Essences",
    "Ultimatum": "SoulCores",
    "Idol": "Idols",
    "Runes": "Runes",
    "Ritual": "Ritual",
    "Expedition": "Expedition",
    "Delirium": "Delirium",
    "Breach": "Breach",
}


def _retry_after_wait(response: httpx.Response, context: str, fallback: int = 4) -> int:
    retry_after = response.headers.get("Retry-After")
    wait = int(retry_after) if retry_after and retry_after.isdigit() else fallback
    if wait > TRADE2_MAX_RETRY_AFTER_WAIT_SECONDS:
        suffix = f"; retry after {retry_after}s" if retry_after else ""
        raise RuntimeError(f"{context} rate limited{suffix}")
    return wait


class ItemBaseHTTP429Error(RuntimeError):
    """Сервер ответил HTTP 429 на запрос рынка основ."""


def _item_base_rate_limit_error(response: httpx.Response, stage: str) -> ItemBaseHTTP429Error:
    seconds = math.ceil(trade2_rate_limit_delay(response.headers, status_code=429)) or 60
    return ItemBaseHTTP429Error(f"trade2 {stage} rate limited; retry after {seconds}s")


CATEGORY_RU = {
    "Currency": "Валюта",
    "Forgemarks": "Знаки кузни и крови",
    "Verisium": "Веризий",
    "Vaal": "Ваал",
    "Incursion": "Ваал / Инкурсия",
    "Delirium": "Жидкие эмоции",
    "Breach": "Разлом / Катализаторы",
    "Ritual": "Ритуал / Омены",
    "Expedition": "Экспедиция",
    "Fragments": "Проходки и фрагменты",
    "Abyss": "Бездны",
    "Essences": "Эссенции",
    "Runes": "Руны",
    "Ultimatum": "Ультиматум / ядра душ",
    "Idol": "Идолы",
    "UncutGems": "Неограненные камни",
    "LineageSupportGems": "Родословные камни поддержки",
    "Waystones": "Камни пути",
}

ITEM_RU = {
    "Chaos Orb": "Сфера хаоса",
    "Exalted Orb": "Сфера возвышения",
    "Divine Orb": "Божественная сфера",
    "Mirror of Kalandra": "Зеркало Каландры",
    "Orb of Annulment": "Сфера отмены",
    "Perfect Exalted Orb": "Идеальная сфера возвышения",
    "Greater Exalted Orb": "Великая сфера возвышения",
    "Perfect Chaos Orb": "Идеальная сфера хаоса",
    "Greater Chaos Orb": "Великая сфера хаоса",
    "Diluted Liquid Ire": "Разбавленный жидкий гнев",
    "Diluted Liquid Guilt": "Разбавленная жидкая вина",
    "Diluted Liquid Greed": "Разбавленная жидкая жадность",
    "Liquid Paranoia": "Жидкая паранойя",
    "Liquid Envy": "Жидкая зависть",
    "Liquid Disgust": "Жидкое отвращение",
    "Liquid Despair": "Жидкое отчаяние",
    "Concentrated Liquid Fear": "Концентрированный жидкий страх",
    "Concentrated Liquid Suffering": "Концентрированное жидкое страдание",
    "Concentrated Liquid Isolation": "Концентрированное жидкое одиночество",
    "Simulacrum Splinter": "Осколок Симулякра",
    "Simulacrum": "Симулякр",
    "Kulemak's Invitation": "Приглашение Кулемака",
}

EMOTION_CHAIN = [
    "diluted-liquid-ire",
    "diluted-liquid-guilt",
    "diluted-liquid-greed",
    "liquid-paranoia",
    "liquid-envy",
    "liquid-disgust",
    "liquid-despair",
    "concentrated-liquid-fear",
    "concentrated-liquid-suffering",
    "concentrated-liquid-isolation",
]

LOW_VOLUME_THRESHOLD = 10.0
SIGNAL_MARGIN_THRESHOLD = 0.08
WEAK_MARGIN_THRESHOLD = 0.02


def _headers(extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if extra:
        headers.update(extra)
    return headers


def _image_url(path: str | None) -> str | None:
    if not path:
        return None
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return f"{POE_SITE_BASE}{path}"


def _poe2db_url(path: str | None) -> str:
    raw = str(path or "").strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://")):
        return raw
    if raw.startswith("/"):
        return urljoin(POE2DB_BASE, raw)
    return urljoin(f"{POE2DB_RU_BASE}/", raw)


def _currency_id(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    normalized = re.sub(r"[^a-z0-9]+", "-", raw).strip("-")
    return CURRENCY_ID_ALIASES.get(normalized, normalized)


def _currency_rate_value(row: dict[str, Any]) -> float | None:
    for key in ("best", "median"):
        value = _to_float(row.get(key))
        if value is not None and value > 0:
            return value
    return None


def _localized_entry_texts(payload: dict[str, Any] | None) -> dict[str, dict[str, str]]:
    localized: dict[str, dict[str, str]] = {}
    if not payload:
        return localized
    for category in payload.get("result", []):
        category_id = category.get("id")
        if not category_id:
            continue
        localized[category_id] = {
            entry.get("id"): entry.get("text")
            for entry in category.get("entries", [])
            if entry.get("id") and entry.get("id") != "sep" and entry.get("text")
        }
    return localized


def normalize_static_entries(
    payload: dict[str, Any],
    localized_payload: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, str | None]]]:
    localized = _localized_entry_texts(localized_payload)
    categories: dict[str, list[dict[str, str | None]]] = {}
    for category in payload.get("result", []):
        category_id = category.get("id")
        if not category_id:
            continue
        entries = []
        for entry in category.get("entries", []):
            entry_id = entry.get("id")
            text = entry.get("text")
            if not entry_id or entry_id == "sep" or not text:
                continue
            entries.append(
                {
                    "id": entry_id,
                    "text": text,
                    "text_ru": localized.get(category_id, {}).get(entry_id) or ITEM_RU.get(text, text),
                    "image": _image_url(entry.get("image")),
                }
            )
        categories[category_id] = entries
    return categories


def normalize_exchange_result(payload: dict[str, Any], limit: int = 50) -> dict[str, Any]:
    rows = []
    for entry in list((payload.get("result") or {}).values())[:limit]:
        listing = entry.get("listing") or {}
        account = listing.get("account") or {}
        for offer in listing.get("offers") or []:
            exchange = offer.get("exchange") or {}
            item = offer.get("item") or {}
            have_amount = exchange.get("amount")
            want_amount = item.get("amount")
            ratio = None
            try:
                if have_amount and want_amount:
                    ratio = float(want_amount) / float(have_amount)
            except (TypeError, ValueError, ZeroDivisionError):
                ratio = None
            rows.append(
                {
                    "seller": account.get("name") or "",
                    "online": bool(account.get("online")),
                    "indexed": listing.get("indexed") or "",
                    "have_currency": exchange.get("currency") or "",
                    "have_amount": have_amount,
                    "want_currency": item.get("currency") or "",
                    "want_amount": want_amount,
                    "stock": item.get("stock"),
                    "ratio": ratio,
                }
            )
    return {
        "query_id": payload.get("id"),
        "total": payload.get("total") or len(rows),
        "rows": rows,
    }


async def get_trade_leagues() -> list[dict[str, str]]:
    cached = TRADE_LEAGUES_CACHE.get("data")
    if cached and time.time() - float(TRADE_LEAGUES_CACHE.get("created_ts") or 0) < TRADE_LEAGUES_CACHE_TTL:
        return cached

    last_exc: Exception | None = None
    async with TRADE_LEAGUES_LOCK:
        cached = TRADE_LEAGUES_CACHE.get("data")
        if cached and time.time() - float(TRADE_LEAGUES_CACHE.get("created_ts") or 0) < TRADE_LEAGUES_CACHE_TTL:
            return cached
        for attempt in range(3):
            try:
                async with _poe2_httpx_client(headers=_headers(), timeout=30) as client:
                    response = await trade2_rate_limited_request(
                        lambda: client.get(f"{TRADE2_BASE}/data/leagues"),
                        route_key=_trade2_route_key(client),
                    )
                    if response.status_code == 429 and attempt < 2:
                        wait = _retry_after_wait(response, "trade2 leagues", fallback=2 * (attempt + 1))
                        await asyncio.sleep(wait)
                        continue
                    response.raise_for_status()
                leagues = response.json().get("result", [])
                result = [
                    {
                        "id": league.get("id", ""),
                        "text": league.get("text") or league.get("id", ""),
                        "realm": league.get("realm", "poe2"),
                    }
                    for league in leagues
                    if league.get("realm") == "poe2" and league.get("id")
                ]
                TRADE_LEAGUES_CACHE["created_ts"] = time.time()
                TRADE_LEAGUES_CACHE["data"] = result
                return result
            except (httpx.HTTPStatusError, httpx.RequestError, RuntimeError) as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(2 * (attempt + 1))
        cached = TRADE_LEAGUES_CACHE.get("data")
        if cached:
            return cached
    raise last_exc if last_exc else RuntimeError("trade leagues fetch failed")


async def get_trade_static() -> dict[str, list[dict[str, str | None]]]:
    cached = TRADE_STATIC_CACHE.get("data")
    if cached and time.time() - float(TRADE_STATIC_CACHE.get("created_ts") or 0) < TRADE_STATIC_CACHE_TTL:
        return cached

    async with TRADE_STATIC_LOCK:
        cached = TRADE_STATIC_CACHE.get("data")
        if cached and time.time() - float(TRADE_STATIC_CACHE.get("created_ts") or 0) < TRADE_STATIC_CACHE_TTL:
            return cached
        try:
            async with _poe2_httpx_client(headers=_headers(), timeout=30) as client:
                response, ru_response = await asyncio.gather(
                    trade2_rate_limited_request(
                        lambda: client.get(f"{TRADE2_BASE}/data/static"),
                        route_key=_trade2_route_key(client),
                    ),
                    trade2_rate_limited_request(
                        lambda: client.get(f"{TRADE2_RU_BASE}/data/static"),
                        route_key=_trade2_route_key(client),
                    ),
                )
                response.raise_for_status()
                ru_response.raise_for_status()
            data = normalize_static_entries(response.json(), ru_response.json())
            TRADE_STATIC_CACHE["created_ts"] = time.time()
            TRADE_STATIC_CACHE["data"] = data
            return data
        except Exception:
            cached = TRADE_STATIC_CACHE.get("data")
            if cached:
                return cached
            raise


async def _post_exchange(
    league: str,
    have: list[str],
    want: list[str],
    status: str = "online",
) -> dict[str, Any]:
    body = {
        "exchange": {
            "status": {"option": status},
            "have": have,
            "want": want,
        }
    }
    async with _poe2_httpx_client(
        headers=_headers({"Content-Type": "application/json"}),
        timeout=30,
    ) as client:
        url = f"{TRADE2_BASE}/exchange/poe2/{quote(league, safe='')}"
        response = await trade2_rate_limited_request(
            lambda: client.post(url, json=body),
            route_key=_trade2_route_key(client),
        )
        if response.status_code == 429:
            wait = _retry_after_wait(response, "trade2 exchange")
            await asyncio.sleep(wait)
            response = await trade2_rate_limited_request(
                lambda: client.post(url, json=body),
                route_key=_trade2_route_key(client),
            )
        response.raise_for_status()
    return response.json()


async def get_category_rates(
    league: str,
    category: str,
    target: str = "divine",
    status: str = "any",
    force_refresh: bool = False,
) -> dict[str, Any]:
    cache_key = SQLiteCacheManager.get_dict_key("rate", league, category, target, status)
    if not force_refresh:
        cached = SQLiteCacheManager.get(cache_key)
        if cached:
            cached["cached"] = True
            for row in cached.get("rows") or []:
                if "execution" not in row:
                    row["execution"] = execution_quality(row, snapshot_ts=cached.get("created_ts"))
            if "advice" not in cached:
                cached["advice"] = build_trade_advice(category, cached.get("rows") or [], target, snapshot_ts=cached.get("created_ts"))
            if "recipes" not in cached:
                cached["recipes"] = analyze_recipes(category, cached.get("rows") or [], target, snapshot_ts=cached.get("created_ts"))
            return cached

    categories = await get_trade_static()
    entries = categories.get(category, [])
    query_ids = []
    errors = []
    source = "trade2"

    poe_ninja_rates = None
    try:
        poe_ninja_rates = await _get_poe_ninja_rates(league, category, target)
    except Exception as exc:
        errors.append({"source": "poe.ninja", "error": str(exc)})

    if poe_ninja_rates:
        source = "poe.ninja"
        rate_by_id = {row["id"]: row for row in poe_ninja_rates.get("rows", []) if row.get("id")}
    else:
        ids = [entry["id"] for entry in entries if entry.get("id") and entry.get("id") != target]
        all_rows: list[dict[str, Any]] = []
        for chunk in _chunked(ids, 5):
            try:
                payload = await _post_exchange(league, chunk, [target], status=status)
                query_ids.append(payload.get("id"))
                all_rows.extend(normalize_exchange_result(payload, limit=250).get("rows", []))
            except Exception as exc:
                errors.append({"items": chunk, "error": str(exc)})
            await asyncio.sleep(DEFAULT_RATE_LIMIT_DELAY)
        rate_by_id = {entry["id"]: _rate_stats(all_rows, entry["id"]) for entry in entries}

    created_ts = time.time()
    rows = []
    for entry in entries:
        item_id = entry["id"]
        stats = rate_by_id.get(item_id, {})
        row = (
            {
                "id": item_id,
                "text": entry["text"],
                "text_ru": entry.get("text_ru") or entry["text"],
                "image": entry.get("image"),
                "best": stats.get("best"),
                "median": stats.get("median"),
                "offers": stats.get("offers", 0),
                "volume": stats.get("volume", 0),
                "change": stats.get("change"),
                "sparkline": stats.get("sparkline", []),
                "sparkline_kind": stats.get("sparkline_kind"),
                "max_volume_currency": stats.get("max_volume_currency"),
                "max_volume_rate": stats.get("max_volume_rate"),
            }
        )
        row["execution"] = execution_quality(row, snapshot_ts=created_ts)
        rows.append(row)

    snapshot = {
        "created_ts": created_ts,
        "league": league,
        "category": category,
        "target": target,
        "status": status,
        "query_ids": [query_id for query_id in query_ids if query_id],
        "source": source,
        "rows": rows,
        "errors": errors,
    }
    result = {
        "created_ts": snapshot["created_ts"],
        "league": league,
        "category": category,
        "target": target,
        "status": status,
        "rows": rows,
        "advice": build_trade_advice(category, rows, target, snapshot_ts=snapshot["created_ts"]),
        "recipes": analyze_recipes(category, rows, target, snapshot_ts=snapshot["created_ts"]),
        "errors": errors,
        "source": source,
        "cached": False,
    }
    log_market_history(snapshot, history_path=HISTORY_PATH)
    SQLiteCacheManager.set(cache_key, result, 300)
    return result


async def get_exchange_offers(
    league: str,
    have: str,
    want: str,
    status: str = "online",
) -> dict[str, Any]:
    return normalize_exchange_result(await _post_exchange(league, [have], [want], status=status))


async def get_exchange_offers_many(
    league: str,
    have: str,
    want: list[str],
    status: str = "online",
) -> dict[str, Any]:
    wants = [item for item in want if item and item != have]
    if not wants:
        return {"query_id": None, "total": 0, "rows": []}
    return normalize_exchange_result(await _post_exchange(league, [have], wants, status=status), limit=250)


async def _post_search(
    league: str,
    query: dict[str, Any],
    sort: dict[str, str] | None = None,
    api_base: str = TRADE2_RU_BASE,
    rough: bool = False,
) -> dict[str, Any]:
    body = {"query": query, "sort": sort or {"price": "asc"}}
    request_timeout = ITEM_BASE_MARKET_ROUGH_REQUEST_TIMEOUT if rough else None
    async with _poe2_httpx_client(
        headers=_headers({"Content-Type": "application/json"}),
        timeout=30,
        single_attempt=rough,
    ) as client:
        url = f"{api_base}/search/poe2/{quote(league, safe='')}"
        response = await trade2_rate_limited_request(
            lambda: asyncio.wait_for(client.post(url, json=body), timeout=request_timeout),
            route_key=_trade2_route_key(client),
            background=rough,
            pacing_group="search",
        )
        if rough and response.status_code == 429:
            raise _item_base_rate_limit_error(response, "search")
        if response.status_code == 429:
            wait = _retry_after_wait(response, "trade2 search")
            await asyncio.sleep(wait)
            response = await trade2_rate_limited_request(
                lambda: client.post(url, json=body),
                route_key=_trade2_route_key(client),
                background=rough,
            )
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            suffix = f"; retry after {retry_after}s" if retry_after else ""
            raise RuntimeError(f"trade2 search rate limited{suffix}")
        response.raise_for_status()
    return response.json()


async def _fetch_trade_items(
    ids: list[str],
    query_id: str,
    limit: int = 60,
    api_base: str = TRADE2_RU_BASE,
    rough: bool = False,
) -> list[dict[str, Any]]:
    selected_ids = [item_id for item_id in ids[:limit] if item_id]
    if not selected_ids:
        return []
    results: list[dict[str, Any]] = []
    request_timeout = ITEM_BASE_MARKET_ROUGH_REQUEST_TIMEOUT if rough else None
    async with _poe2_httpx_client(headers=_headers(), timeout=30, single_attempt=rough) as client:
        chunks = _chunked(selected_ids, 10)
        for index, chunk_ids in enumerate(chunks):
            chunk = ",".join(chunk_ids)
            url = f"{api_base}/fetch/{chunk}"
            response = await trade2_rate_limited_request(
                lambda: asyncio.wait_for(client.get(url, params={"query": query_id}), timeout=request_timeout),
                route_key=_trade2_route_key(client),
                background=rough,
                pacing_group="fetch",
            )
            if rough and response.status_code == 429:
                raise _item_base_rate_limit_error(response, "fetch")
            if response.status_code == 429:
                wait = _retry_after_wait(response, "trade2 fetch")
                await asyncio.sleep(wait)
                response = await trade2_rate_limited_request(
                    lambda: client.get(url, params={"query": query_id}),
                    route_key=_trade2_route_key(client),
                    background=rough,
                )
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                suffix = f"; retry after {retry_after}s" if retry_after else ""
                raise RuntimeError(f"trade2 fetch rate limited{suffix}")
            response.raise_for_status()
            results.extend(response.json().get("result") or [])
            if index < len(chunks) - 1:
                await asyncio.sleep(DEFAULT_RATE_LIMIT_DELAY)
    return results


def _priced_trade_filters(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    filters = {
        "trade_filters": {
            "filters": {
                "sale_type": {"option": "priced"},
            }
        }
    }
    if extra:
        filters["trade_filters"]["filters"].update(extra)
    return filters


def _base_market_item_id(value: str) -> str:
    text = _clean_trade_text(value).lower()
    text = re.sub(r"[^0-9a-zа-яё]+", "-", text, flags=re.IGNORECASE)
    text = text.strip("-")
    return f"base:{text or 'unknown'}"


def _item_base_icon_key(category_id: str = "", label: str = "", base_type: str = "") -> str:
    value = f"{category_id} {label} {base_type}".lower()
    if "ring" in value or "кольц" in value:
        return "ring"
    if "amulet" in value or "амулет" in value:
        return "amulet"
    if "belt" in value or "пояс" in value:
        return "belt"
    if "boot" in value or "sandals" in value or "сапог" in value or "сандал" in value:
        return "boots"
    if "helmet" in value or "tiara" in value or "mask" in value or "шлем" in value or "тиар" in value or "маск" in value:
        return "helmet"
    if "robe" in value or "raiment" in value or "одея" in value or "роб" in value:
        return "robe"
    if "armour" in value or "body" in value or "jacket" in value or "брон" in value or "куртк" in value:
        return "armour"
    if "crossbow" in value or "арбалет" in value:
        return "crossbow"
    if "shortbow" in value or "bow" in value or "лук" in value:
        return "bow"
    if "quarterstaff" in value or "staff" in value or "посох" in value:
        return "staff"
    if "sceptre" in value or "скипетр" in value:
        return "sceptre"
    if "wand" in value or "жезл" in value:
        return "wand"
    if "focus" in value or "фокус" in value:
        return "focus"
    if "shield" in value or "buckler" in value or "щит" in value or "баклер" in value:
        return "shield"
    return "base"


def _item_base_icon_svg(icon_key: str) -> str:
    color, label = ITEM_BASE_ICON_STYLES.get(icon_key, ITEM_BASE_ICON_STYLES["base"])
    return (
        "<svg xmlns='http://www.w3.org/2000/svg' width='64' height='64' viewBox='0 0 64 64'>"
        "<rect width='64' height='64' rx='10' fill='#0b1720'/>"
        f"<circle cx='32' cy='26' r='18' fill='{color}' fill-opacity='.22' stroke='{color}' stroke-width='3'/>"
        f"<text x='32' y='48' text-anchor='middle' font-family='Arial,sans-serif' font-size='13' font-weight='700' fill='{color}'>{label}</text>"
        "</svg>"
    )


def _item_base_icon_data_url(icon_key: str) -> str:
    svg = _item_base_icon_svg(icon_key)
    return f"data:image/svg+xml;utf8,{quote(svg, safe='')}"


def _item_base_generated_icon_url(icon_key: str) -> str:
    safe_key = re.sub(r"[^a-z0-9_-]+", "-", str(icon_key or "base").lower()).strip("-") or "base"
    icon_dir = ITEM_BASE_ICON_DIR / "generated"
    icon_dir.mkdir(parents=True, exist_ok=True)
    icon_path = icon_dir / f"{safe_key}.svg"
    expected_svg = _item_base_icon_svg(safe_key)
    if not icon_path.exists() or icon_path.read_text(encoding="utf-8") != expected_svg:
        icon_path.write_text(expected_svg, encoding="utf-8")
    return f"/icons/item-bases/generated/{safe_key}.svg"


def _item_base_is_generated_icon_url(image: str) -> bool:
    return image.startswith("/icons/item-bases/generated/")


def _item_base_icon_slug(item_id: str) -> str:
    slug = str(item_id or "").removeprefix("base:").strip() or "unknown"
    return re.sub(r"[^0-9a-zа-яё_-]+", "-", slug, flags=re.IGNORECASE).strip("-") or "unknown"


def _item_base_existing_local_icon_url(item_id: str) -> str | None:
    slug = _item_base_icon_slug(item_id)
    for ext in (".png", ".webp", ".jpg", ".jpeg", ".gif", ".svg"):
        icon_path = ITEM_BASE_ICON_DIR / f"{slug}{ext}"
        if icon_path.exists():
            return f"/icons/item-bases/{icon_path.name}"
        bundled_path = ITEM_BASE_BUNDLED_ICON_DIR / f"{slug}{ext}"
        if bundled_path.exists():
            return f"/static/item-base-icons/{bundled_path.name}"
    return None


def _item_base_local_icon_path(item_id: str, source_url: str, content_type: str | None = None) -> tuple[Any, str]:
    slug = _item_base_icon_slug(item_id)
    ext = ".png"
    source_ext_match = re.search(r"\.(png|jpg|jpeg|webp|gif)(?:[?#].*)?$", source_url, flags=re.IGNORECASE)
    if content_type and "svg" in content_type.lower():
        ext = ".svg"
    elif source_ext_match:
        ext = "." + source_ext_match.group(1).lower().replace("jpeg", "jpg")
    icon_path = ITEM_BASE_ICON_DIR / f"{slug}{ext}"
    return icon_path, f"/icons/item-bases/{icon_path.name}"


async def _cache_item_base_remote_icon(item_id: str, source_url: str | None) -> str | None:
    if not source_url or source_url.startswith("data:") or source_url.startswith("/icons/"):
        return source_url
    url = _image_url(source_url)
    if not url:
        return None
    icon_path, local_url = _item_base_local_icon_path(item_id, url)
    if icon_path.exists():
        return local_url
    ITEM_BASE_ICON_DIR.mkdir(parents=True, exist_ok=True)
    try:
        async with _poe2_httpx_client(
            headers=_headers({"Accept": "image/avif,image/webp,image/png,image/svg+xml,image/*,*/*"}),
            timeout=20,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
        content_type = response.headers.get("Content-Type") or ""
        if "image" not in content_type.lower() and not response.content.startswith(b"<svg"):
            return source_url
        icon_path, local_url = _item_base_local_icon_path(item_id, url, content_type)
        icon_path.write_bytes(response.content)
        return local_url
    except Exception:
        return source_url


def _ensure_item_base_catalog_icons(bases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched = []
    for base in bases:
        icon_key = str(base.get("icon_key") or _item_base_icon_key(str(base.get("category") or ""), str(base.get("category_label") or ""), str(base.get("type") or "")))
        item_id = str(base.get("id") or _base_market_item_id(str(base.get("type") or base.get("query_type") or "")))
        image = str(base.get("image") or "")
        local_image = _item_base_existing_local_icon_url(item_id)
        if local_image and (not image or image.startswith("data:") or image.startswith("/icons/item-bases/")):
            image = local_image
        elif not image or image.startswith("data:") or _item_base_is_generated_icon_url(image):
            image = _item_base_generated_icon_url(icon_key)
        enriched.append({**base, "id": item_id, "icon_key": icon_key, "image": image})
    return enriched


async def _cache_item_base_catalog_icons(bases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bases = _ensure_item_base_catalog_icons(bases)
    semaphore = asyncio.Semaphore(6)

    async def enrich(base: dict[str, Any]) -> dict[str, Any]:
        image = str(base.get("image") or "")
        if not image or image.startswith("data:") or image.startswith("/icons/"):
            return base
        async with semaphore:
            local_image = await _cache_item_base_remote_icon(str(base.get("id") or ""), image)
        return {**base, "image": local_image or image}

    return await asyncio.gather(*(enrich(base) for base in bases))


async def _cache_item_base_listing_icon(row: dict[str, Any], clean_lots: list[dict[str, Any]]) -> str | None:
    icon = next((str(lot.get("icon") or "") for lot in clean_lots if lot.get("icon")), "")
    if not icon:
        return None
    try:
        return await asyncio.wait_for(_cache_item_base_remote_icon(str(row.get("id") or ""), icon), timeout=3)
    except asyncio.TimeoutError:
        return None


def _item_base_category_ru(category_id: str, label: str) -> str:
    key_values = [category_id.lower(), label.lower()]
    for key in key_values:
        if key in ITEM_BASE_CATEGORY_RU:
            return ITEM_BASE_CATEGORY_RU[key]
    return ITEM_BASE_CATEGORY_RU.get(_item_base_icon_key(category_id, label), label or "Основы")


def _item_base_fallback_catalog() -> list[dict[str, Any]]:
    bases = []
    for item in ITEM_BASE_FALLBACKS:
        icon_key = str(item.get("icon_key") or "base")
        base_type = str(item["type"])
        bases.append(
            {
                "id": _base_market_item_id(base_type),
                "type": base_type,
                "type_ru": str(item.get("type_ru") or ITEM_BASE_RU.get(base_type) or base_type),
                "query_type": base_type,
                "category": str(item.get("category") or "fallback"),
                "category_label": "Fallback",
                "category_label_ru": str(item.get("category_ru") or "Резервный каталог"),
                "icon_key": icon_key,
                "image": _item_base_generated_icon_url(icon_key),
            }
        )
    return bases


def save_item_base_catalog_snapshot(
    payload: dict[str, Any],
    path: Any = None,
) -> None:
    bases = _ensure_item_base_catalog_icons(payload.get("bases") or [])
    if not isinstance(bases, list) or not bases:
        return
    snapshot = {
        "schema_version": ITEM_BASE_CATALOG_SCHEMA_VERSION,
        "created_ts": payload.get("created_ts") or time.time(),
        "source": payload.get("source") or "trade2/data/items",
        "total": payload.get("total") or len(bases),
        "bases": bases,
        "errors": payload.get("errors") or [],
    }
    path = ITEM_BASE_CATALOG_PATH if path is None else path
    path = DATA_DIR / str(path) if not hasattr(path, "parent") else path
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(f"{path.suffix}.tmp")
    temp_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(path)


def load_item_base_catalog_snapshot(path: Any = None) -> dict[str, Any] | None:
    path = ITEM_BASE_CATALOG_PATH if path is None else path
    path = DATA_DIR / str(path) if not hasattr(path, "parent") else path
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    bases = payload.get("bases")
    if payload.get("schema_version") != ITEM_BASE_CATALOG_SCHEMA_VERSION or not isinstance(bases, list) or not bases:
        return None
    return {
        "schema_version": ITEM_BASE_CATALOG_SCHEMA_VERSION,
        "created_ts": _to_float(payload.get("created_ts")) or 0.0,
        "source": payload.get("source") or "stored:item_base_catalog",
        "total": int(payload.get("total") or len(bases)),
        "bases": _ensure_item_base_catalog_icons(bases),
        "errors": payload.get("errors") or [],
    }


def load_bundled_item_base_catalog_snapshot(path: Any = None) -> dict[str, Any] | None:
    path = ITEM_BASE_BUNDLED_CATALOG_PATH if path is None else path
    snapshot = load_item_base_catalog_snapshot(path=path)
    if not snapshot:
        return None
    return {
        **snapshot,
        "source": "bundled:item_base_catalog_seed",
        "errors": [],
    }


def _is_trusted_item_base_catalog_source(source: Any) -> bool:
    value = str(source or "")
    return (
        "trade2/data/items" in value
        or "PathOfBuilding-PoE2/Data/Bases" in value
        or value.startswith("bundled:item_base_catalog_seed")
    )


def _is_pob_item_base_catalog_source(source: Any) -> bool:
    return "PathOfBuilding-PoE2/Data/Bases" in str(source or "")


def _entry_text(entry: dict[str, Any]) -> str:
    return str(entry.get("text") or entry.get("name") or entry.get("type") or "").strip()


def _entry_query_text(entry: dict[str, Any]) -> str:
    return str(entry.get("type") or entry.get("text") or entry.get("name") or "").strip()


def _skip_item_base_category(category_id: str, label: str) -> bool:
    value = f"{category_id} {label}".lower()
    return bool(
        re.search(
            r"currency|fragment|gem|flask|map|waystone|tablet|rune|soul|"
            r"essence|omen|delirium|breach|expedition|ritual|ultimatum|"
            r"sanctum|relic|jewel|самоцвет|card|hideout|microtransaction",
            value,
        )
    )


def _skip_item_base_name(name: str) -> bool:
    value = str(name or "").strip().lower()
    if not value:
        return True
    return bool(re.search(r"\[(?:dnt|unused)|\bdnt\b|\bunused\b", value))


def _item_base_class_keys(base: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    for field in (
        "base_class",
        "base_class_label",
        "base_class_label_ru",
        "category",
        "category_label",
        "category_label_ru",
        "icon_key",
        "pob_file",
    ):
        key = _lookup_text_key(base.get(field))
        if key:
            keys.add(key)
    return keys


def _skip_item_base_class(base: dict[str, Any]) -> bool:
    return bool(_item_base_class_keys(base) & ITEM_BASE_DISABLED_CLASS_KEYS)


def _item_base_market_priority(base: dict[str, Any]) -> int:
    priority = _to_int(base.get("market_priority"))
    if priority is not None and priority > 0:
        return priority
    for field in ("type", "type_ru", "query_type", "text", "text_ru"):
        type_priority = ITEM_BASE_MARKET_PRIORITY_BY_TYPE.get(_lookup_text_key(base.get(field)))
        if type_priority is not None:
            return type_priority
    class_priorities = [
        ITEM_BASE_MARKET_PRIORITY_BY_CLASS[key]
        for key in _item_base_class_keys(base)
        if key in ITEM_BASE_MARKET_PRIORITY_BY_CLASS
    ]
    return min(class_priorities, default=ITEM_BASE_MARKET_PRIORITY_DEFAULT)


def _item_base_catalog_sort_key(base: dict[str, Any]) -> tuple[Any, ...]:
    return (
        _item_base_market_priority(base),
        _lookup_text_key(base.get("category_label_ru") or base.get("category_label")),
        _lookup_text_key(base.get("type_ru") or base.get("type") or base.get("query_type")),
    )


def _filter_item_base_catalog_entries(bases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    filtered = []
    for base in bases:
        if _skip_item_base_class(base):
            continue
        category_id = str(base.get("category") or "").strip()
        category_label = str(base.get("category_label") or base.get("category_label_ru") or "").strip()
        if category_id and _skip_item_base_category(category_id, category_label):
            continue
        values = [
            str(base.get("type") or ""),
            str(base.get("type_ru") or ""),
            str(base.get("query_type") or ""),
            str(base.get("text") or ""),
            str(base.get("text_ru") or ""),
        ]
        if any(_skip_item_base_name(value) for value in values if value):
            continue
        filtered.append(base)
    return sorted(filtered, key=_item_base_catalog_sort_key)


def normalize_item_base_catalog(
    payload: dict[str, Any] | None,
    localized_payload: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    if not payload:
        return []
    localized_categories = {
        category.get("id"): category
        for category in (localized_payload or {}).get("result", [])
        if category.get("id")
    }
    bases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for category in payload.get("result", []):
        category_id = str(category.get("id") or "").strip()
        category_label = str(category.get("label") or category.get("text") or category_id).strip()
        if not category_id or _skip_item_base_category(category_id, category_label):
            continue
        entries = category.get("entries") or []
        localized_entries = (localized_categories.get(category_id) or {}).get("entries") or []
        for index, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            text = _entry_text(entry)
            query_type = _entry_query_text(entry) or text
            if not text or not query_type or _skip_item_base_name(text) or _skip_item_base_name(query_type):
                continue
            localized_entry = localized_entries[index] if index < len(localized_entries) and isinstance(localized_entries[index], dict) else {}
            text_ru = _entry_text(localized_entry) or ITEM_BASE_RU.get(text) or text
            query_type_ru = _entry_query_text(localized_entry) or ITEM_BASE_RU.get(query_type) or text_ru
            if _skip_item_base_name(text_ru) or _skip_item_base_name(query_type_ru):
                continue
            key = _lookup_text_key(query_type)
            if not key or key in seen:
                continue
            seen.add(key)
            icon_key = _item_base_icon_key(category_id, category_label, query_type)
            image = _image_url(entry.get("image") or entry.get("icon") or localized_entry.get("image") or localized_entry.get("icon"))
            bases.append(
                {
                    "id": _base_market_item_id(query_type),
                    "type": text,
                    "type_ru": text_ru,
                    "query_type": query_type_ru or query_type,
                    "category": category_id,
                    "category_label": category_label,
                    "category_label_ru": str((localized_categories.get(category_id) or {}).get("label") or _item_base_category_ru(category_id, category_label)),
                    "icon_key": icon_key,
                    "image": image or _item_base_generated_icon_url(icon_key),
                }
            )
    bases = _filter_item_base_catalog_entries(bases)
    bases.sort(key=lambda item: (_lookup_text_key(item.get("category_label")), _lookup_text_key(item.get("type"))))
    return bases


def _poe2db_item_class_links(html: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(html or "", "html.parser")
    classes: list[dict[str, str]] = []
    seen: set[str] = set()
    for anchor in soup.select("a.ItemClasses"):
        href = str(anchor.get("href") or "").strip()
        label_ru = anchor.get_text(" ", strip=True)
        if not href or not label_ru or href.startswith(("http", "/", "#")):
            continue
        if href not in POE2DB_ITEM_BASE_CLASS_SLUGS:
            continue
        container = anchor.find_parent("div", class_="itemList")
        group_label_ru = ""
        if container:
            group = container.select_one("span.disabled")
            group_label_ru = group.get_text(" ", strip=True) if group else ""
        if _skip_item_base_category(href, f"{group_label_ru} {label_ru}"):
            continue
        key = href.lower()
        if key in seen:
            continue
        seen.add(key)
        classes.append({"slug": href, "label_ru": label_ru, "group_label_ru": group_label_ru or label_ru})
    return classes


def _parse_poe2db_item_class_bases(html: str, item_class: dict[str, str]) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html or "", "html.parser")
    slug = str(item_class.get("slug") or "").strip()
    label_ru = str(item_class.get("label_ru") or slug).strip()
    group_label_ru = str(item_class.get("group_label_ru") or label_ru).strip()
    bases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in soup.select("div.d-flex.border-top.rounded"):
        name_anchor = next((anchor for anchor in card.select("a.whiteitem") if anchor.get_text(" ", strip=True)), None)
        if not name_anchor:
            continue
        name_ru = name_anchor.get_text(" ", strip=True)
        if _skip_item_base_name(name_ru):
            continue
        key = _lookup_text_key(name_ru)
        if not key or key in seen:
            continue
        seen.add(key)
        href = str(name_anchor.get("href") or "").strip()
        image = ""
        image_node = card.select_one("img.panel-item-icon") or card.select_one("img")
        if image_node:
            image = _poe2db_url(image_node.get("src"))
        icon_key = _item_base_icon_key(slug, label_ru, name_ru)
        bases.append(
            {
                "id": _base_market_item_id(name_ru),
                "type": name_ru,
                "type_ru": name_ru,
                "query_type": name_ru,
                "category": slug,
                "category_label": label_ru,
                "category_label_ru": label_ru,
                "group_label_ru": group_label_ru,
                "poe2db_slug": href,
                "icon_key": icon_key,
                "image": image or _item_base_generated_icon_url(icon_key),
            }
        )
    return bases


async def _fetch_poe2db_item_base_catalog() -> list[dict[str, Any]]:
    headers = _headers({"Accept": "text/html,application/xhtml+xml"})
    async with outbound_httpx_client(headers=headers, timeout=30, follow_redirects=True) as client:
        response = await client.get(f"{POE2DB_RU_BASE}/Items")
        response.raise_for_status()
        item_classes = _poe2db_item_class_links(response.text)
        semaphore = asyncio.Semaphore(4)

        async def fetch_class(item_class: dict[str, str]) -> list[dict[str, Any]]:
            async with semaphore:
                class_response = await client.get(_poe2db_url(item_class["slug"]))
                class_response.raise_for_status()
            return _parse_poe2db_item_class_bases(class_response.text, item_class)

        results = await asyncio.gather(*(fetch_class(item_class) for item_class in item_classes), return_exceptions=True)

    bases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for result in results:
        if isinstance(result, Exception):
            continue
        for base in result:
            key = _lookup_text_key(base.get("query_type") or base.get("type_ru") or base.get("type"))
            if not key or key in seen:
                continue
            seen.add(key)
            bases.append(base)
    bases.sort(key=lambda item: (_lookup_text_key(item.get("category_label_ru")), _lookup_text_key(item.get("type_ru"))))
    return bases


def _merge_poe2db_item_base_catalog(
    trade_bases: list[dict[str, Any]],
    poe2db_bases: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not trade_bases:
        return list(poe2db_bases)
    if not poe2db_bases:
        return list(trade_bases)
    poe_by_key: dict[str, dict[str, Any]] = {}
    for base in poe2db_bases:
        for key in _base_market_row_keys(base):
            poe_by_key.setdefault(key, base)

    merged: list[dict[str, Any]] = []
    for base in trade_bases:
        match = next((poe_by_key[key] for key in _base_market_row_keys(base) if key in poe_by_key), None)
        if not match:
            merged.append(base)
            continue
        image = str(base.get("image") or "")
        if not image or image.startswith("data:") or _item_base_is_generated_icon_url(image):
            image = str(match.get("image") or image)
        merged.append(
            {
                **base,
                "image": image,
                "poe2db_slug": match.get("poe2db_slug"),
                "group_label_ru": match.get("group_label_ru") or base.get("group_label_ru"),
            }
        )

    merged.sort(
        key=lambda item: (
            _lookup_text_key(item.get("category_label_ru") or item.get("category_label")),
            _lookup_text_key(item.get("type_ru") or item.get("type") or item.get("query_type")),
        )
    )
    return merged


async def _fetch_item_base_catalog_payload(locale: str = "en") -> dict[str, Any]:
    base_url = TRADE2_RU_BASE if locale == "ru" else TRADE2_BASE
    async with _poe2_httpx_client(headers=_headers(), timeout=30) as client:
        response = await trade2_rate_limited_request(
            lambda: client.get(f"{base_url}/data/items"),
            route_key=_trade2_route_key(client),
        )
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After")
            suffix = f"; retry after {retry_after}s" if retry_after else ""
            raise RuntimeError(f"trade2 item catalog rate limited{suffix}")
        response.raise_for_status()
    return response.json()


async def get_item_base_catalog(q: str = "", limit: int = 500) -> dict[str, Any]:
    q = q.strip()
    limit = max(1, min(limit, ITEM_BASE_CATALOG_LIMIT))
    cached = ITEM_BASES_CACHE.get("data")
    if cached and time.time() - float(ITEM_BASES_CACHE.get("created_ts") or 0) < ITEM_BASES_CACHE_TTL:
        bases = _ensure_item_base_catalog_icons(list(cached))
        errors = list(ITEM_BASES_CACHE.get("errors") or [])
        source = str(ITEM_BASES_CACHE.get("source") or "trade2/data/items")
        created_ts = float(ITEM_BASES_CACHE.get("created_ts") or time.time())
    else:
        async with ITEM_BASES_LOCK:
            cached = ITEM_BASES_CACHE.get("data")
            if cached and time.time() - float(ITEM_BASES_CACHE.get("created_ts") or 0) < ITEM_BASES_CACHE_TTL:
                bases = _ensure_item_base_catalog_icons(list(cached))
                errors = list(ITEM_BASES_CACHE.get("errors") or [])
                source = str(ITEM_BASES_CACHE.get("source") or "trade2/data/items")
                created_ts = float(ITEM_BASES_CACHE.get("created_ts") or time.time())
            else:
                errors = []
                catalog_created_ts = None
                poe2db_bases = []
                stored = load_item_base_catalog_snapshot()
                bundled = load_bundled_item_base_catalog_snapshot()
                if stored and _is_pob_item_base_catalog_source(stored.get("source")):
                    bases = list(stored.get("bases") or [])
                    source = str(stored.get("source") or "stored:item_base_catalog")
                    errors = list(stored.get("errors") or [])
                    catalog_created_ts = _to_float(stored.get("created_ts"))
                elif bundled:
                    bases = list(bundled.get("bases") or [])
                    source = str(bundled.get("source") or "bundled:item_base_catalog_seed")
                    errors = list(bundled.get("errors") or [])
                    catalog_created_ts = _to_float(bundled.get("created_ts"))
                else:
                    en_payload = None
                    ru_payload = None
                    for locale in ("en", "ru"):
                        try:
                            payload = await _fetch_item_base_catalog_payload(locale)
                            if locale == "en":
                                en_payload = payload
                            else:
                                ru_payload = payload
                        except Exception as exc:
                            errors.append({"source": f"trade2/data/items:{locale}", "error": str(exc)})
                    bases = normalize_item_base_catalog(en_payload, ru_payload)
                    source = "trade2/data/items"
                    try:
                        poe2db_bases = await _fetch_poe2db_item_base_catalog()
                    except Exception as exc:
                        poe2db_bases = []
                        errors.append({"source": "poe2db/ru/Items", "error": str(exc)})
                    if bases:
                        if ru_payload and poe2db_bases:
                            bases = _merge_poe2db_item_base_catalog(bases, poe2db_bases)
                            source = "trade2/data/items+poe2db"
                    else:
                        stored = load_item_base_catalog_snapshot()
                        if stored and _is_trusted_item_base_catalog_source(stored.get("source")):
                            bases = list(stored.get("bases") or [])
                            if poe2db_bases:
                                bases = _merge_poe2db_item_base_catalog(bases, poe2db_bases)
                                source = "stored:item_base_catalog+poe2db"
                            else:
                                source = "stored:item_base_catalog"
                            errors = [*errors, *list(stored.get("errors") or [])]
                            save_item_base_catalog_snapshot(
                                {
                                    "created_ts": stored.get("created_ts") or time.time(),
                                    "source": stored.get("source") or source,
                                    "total": stored.get("total") or len(bases),
                                    "bases": bases,
                                    "errors": errors,
                                }
                            )
                        elif poe2db_bases:
                            bases = list(poe2db_bases)
                            source = "poe2db/ru/Items"
                        else:
                            bases = _item_base_fallback_catalog()
                            source = "fallback"
                bases = _filter_item_base_catalog_entries(bases)
                if source == "trade2/data/items" and not poe2db_bases:
                    bases = await _cache_item_base_catalog_icons(bases)
                else:
                    bases = _ensure_item_base_catalog_icons(bases)
                created_ts = catalog_created_ts or time.time()
                ITEM_BASES_CACHE["data"] = bases
                ITEM_BASES_CACHE["errors"] = errors
                ITEM_BASES_CACHE["source"] = source
                ITEM_BASES_CACHE["created_ts"] = created_ts
                if bases and source in {"trade2/data/items", "trade2/data/items+poe2db", "poe2db/ru/Items"}:
                    save_item_base_catalog_snapshot(
                        {
                            "created_ts": created_ts,
                            "source": source,
                            "total": len(bases),
                            "bases": bases,
                            "errors": errors,
                        }
                    )
    filtered = _filter_item_bases(bases, q)
    return {
        "schema_version": ITEM_BASE_CATALOG_SCHEMA_VERSION,
        "created_ts": created_ts,
        "source": source,
        "total": len(bases),
        "matched_total": len(filtered),
        "bases": filtered[:limit],
        "errors": errors,
    }


def _filter_item_bases(bases: list[dict[str, Any]], q: str) -> list[dict[str, Any]]:
    q = q.strip().lower()
    if not q:
        return list(bases)
    return [
        base
        for base in bases
        if q in " ".join(
            str(base.get(key) or "")
            for key in (
                "type",
                "type_ru",
                "query_type",
                "category",
                "category_label",
                "category_label_ru",
                "base_class",
                "base_class_label",
                "base_class_label_ru",
            )
        ).lower()
    ]


def _item_base_market_min_ilvl(value: int | None = None) -> int:
    if isinstance(value, int) and value > 0:
        return max(ITEM_BASE_MARKET_MIN_ILVL, value)
    return ITEM_BASE_MARKET_MIN_ILVL


def _item_base_market_query(base_type: str, status: str, min_ilvl: int | None = None) -> dict[str, Any]:
    type_filters: dict[str, Any] = {
        "rarity": {"option": "normal"},
        "ilvl": {"min": _item_base_market_min_ilvl(min_ilvl)},
    }
    filters = _priced_trade_filters()
    filters["type_filters"] = {"filters": type_filters}
    return {
        "status": {"option": status},
        "type": base_type,
        "stats": [{"type": "and", "filters": []}],
        "filters": filters,
    }


def _item_base_market_overview_query(status: str, min_ilvl: int | None = None) -> dict[str, Any]:
    type_filters: dict[str, Any] = {
        "rarity": {"option": "normal"},
        "ilvl": {"min": _item_base_market_min_ilvl(min_ilvl)},
    }
    filters = _priced_trade_filters()
    filters["type_filters"] = {"filters": type_filters}
    return {
        "status": {"option": status},
        "stats": [{"type": "and", "filters": []}],
        "filters": filters,
    }


def _is_clean_item_base_lot(lot: dict[str, Any]) -> bool:
    if _rarity_option(lot.get("rarity")) != "normal":
        return False
    if lot.get("corrupted"):
        return False
    if lot.get("explicit_mods") or lot.get("rune_mods") or lot.get("desecrated_mods"):
        return False
    for mod in lot.get("stat_mods") or []:
        if mod.get("type") in {"explicit", "fractured", "rune", "desecrated", "enchant"}:
            return False
    return True


def _listing_indexed_ts(value: Any) -> float | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = f"{text[:-1]}+00:00"
    try:
        indexed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if indexed.tzinfo is None:
        indexed = indexed.replace(tzinfo=timezone.utc)
    return indexed.timestamp()


def _listing_age_seconds(value: Any, now_ts: float | None = None) -> float | None:
    indexed_ts = _listing_indexed_ts(value)
    if indexed_ts is None:
        return None
    now = time.time() if now_ts is None else now_ts
    return max(0.0, now - indexed_ts)


def _is_stale_listing(lot: dict[str, Any], max_age_seconds: int = MARKET_LISTING_MAX_AGE_SECONDS) -> bool:
    age_seconds = _to_float(lot.get("listed_age_seconds"))
    if age_seconds is None:
        age_seconds = _listing_age_seconds(lot.get("indexed"))
    return age_seconds is not None and age_seconds > max_age_seconds


def _is_high_demand_age_listing(lot: dict[str, Any], max_age_seconds: int = MARKET_LISTING_HIGH_DEMAND_AGE_SECONDS) -> bool:
    age_seconds = _to_float(lot.get("listed_age_seconds"))
    if age_seconds is None:
        age_seconds = _listing_age_seconds(lot.get("indexed"))
    return age_seconds is not None and age_seconds <= max_age_seconds


def _high_demand_count(lots: list[dict[str, Any]]) -> int:
    return sum(1 for lot in lots if _is_high_demand_age_listing(lot))


def _high_demand_fields(lots: list[dict[str, Any]]) -> dict[str, Any]:
    recent_count = _high_demand_count(lots)
    return {
        "recent_listing_count": recent_count,
        "high_demand": recent_count >= MARKET_LISTING_HIGH_DEMAND_COUNT,
        "high_demand_threshold": MARKET_LISTING_HIGH_DEMAND_COUNT,
        "high_demand_age_seconds": MARKET_LISTING_HIGH_DEMAND_AGE_SECONDS,
    }


def _weak_activity_fields(
    lots: list[dict[str, Any]],
    raw_count: int,
    stale_count: int,
    demand_fields: dict[str, Any],
) -> dict[str, Any]:
    fresh_count = len(lots)
    observed_count = max(raw_count, fresh_count + stale_count)
    high_demand = bool(demand_fields.get("high_demand"))
    weak_activity = (
        observed_count >= MARKET_LISTING_WEAK_ACTIVITY_MIN_OBSERVED
        and fresh_count < MARKET_LISTING_WEAK_ACTIVITY_FRESH_COUNT
        and stale_count >= MARKET_LISTING_WEAK_ACTIVITY_MIN_STALE
        and not high_demand
    )
    return {
        "weak_activity": weak_activity,
        "weak_activity_observed_count": observed_count,
        "weak_activity_fresh_threshold": MARKET_LISTING_WEAK_ACTIVITY_FRESH_COUNT,
        "weak_activity_min_observed": MARKET_LISTING_WEAK_ACTIVITY_MIN_OBSERVED,
        "weak_activity_min_stale": MARKET_LISTING_WEAK_ACTIVITY_MIN_STALE,
    }


def _fresh_clean_item_base_lots(
    lots: list[dict[str, Any] | None],
    rates: dict[str, float],
    target: str,
) -> tuple[list[dict[str, Any]], int]:
    clean_lots: list[dict[str, Any]] = []
    stale_count = 0
    for lot in lots:
        if not lot or not _is_clean_item_base_lot(lot):
            continue
        if _is_stale_listing(lot):
            stale_count += 1
            continue
        clean_lots.append(_apply_target_price(lot, rates, target))
    return clean_lots, stale_count


def _base_market_stats(lots: list[dict[str, Any]], raw_count: int, stale_count: int = 0) -> dict[str, Any]:
    native_groups = _base_market_currency_groups(lots)
    best_native = _base_market_best_native(lots)
    demand_fields = _high_demand_fields(lots)
    weak_fields = _weak_activity_fields(lots, raw_count, stale_count, demand_fields)
    raw_values = sorted(lot["price_target"] for lot in lots if isinstance(lot.get("price_target"), float))
    values, outliers = _trim_price_outliers(raw_values)
    if not values:
        return {
            "count": 0,
            "raw_count": raw_count,
            "clean_count": len(lots),
            "stale_count": stale_count,
            **demand_fields,
            **weak_fields,
            "outliers": outliers,
            "low": None,
            "best": None,
            "median": None,
            "market_median": None,
            "avg": None,
            "p25": None,
            "p75": None,
            "max": None,
            "offers": len(lots),
            "volume": len(lots),
            "confidence": "insufficient",
            "best_native": best_native,
            "optimal_native": None,
            "price_currency_groups": native_groups,
        }
    optimal = statistics.median(values)
    return {
        "count": len(values),
        "raw_count": raw_count,
        "clean_count": len(lots),
        "stale_count": stale_count,
        **demand_fields,
        **weak_fields,
        "outliers": outliers,
        "low": values[0],
        "best": values[0],
        "median": values[0],
        "market_median": optimal,
        "optimal": optimal,
        "avg": statistics.mean(values),
        "p25": _percentile(values, 0.25),
        "p75": _percentile(values, 0.75),
        "max": values[-1],
        "offers": len(lots),
        "volume": len(lots),
        "confidence": "medium" if len(values) >= 8 else "low" if len(values) >= 3 else "insufficient",
        "best_native": best_native,
        "optimal_native": _base_market_nearest_native(lots, optimal),
        "price_currency_groups": native_groups,
    }


def _base_market_lot_sort_key(lot: dict[str, Any]) -> tuple[int, float, float, str]:
    price_target = _to_float(lot.get("price_target"))
    price_amount = _to_float(lot.get("price_amount"))
    return (
        0 if price_target is not None else 1,
        price_target if price_target is not None else float("inf"),
        price_amount if price_amount is not None else float("inf"),
        str(lot.get("indexed") or ""),
    )


def _base_market_best_native(lots: list[dict[str, Any]]) -> dict[str, Any] | None:
    for lot in sorted(lots, key=_base_market_lot_sort_key):
        amount = _to_float(lot.get("price_amount"))
        currency = str(lot.get("price_currency") or "").strip()
        if amount is None or not currency:
            continue
        return {
            "amount": amount,
            "currency": currency,
            "price_target": _to_float(lot.get("price_target")),
        }
    return None


def _base_market_nearest_native(lots: list[dict[str, Any]], target_value: float | None) -> dict[str, Any] | None:
    if target_value is None:
        return None
    candidates = []
    for lot in lots:
        amount = _to_float(lot.get("price_amount"))
        currency = str(lot.get("price_currency") or "").strip()
        price_target = _to_float(lot.get("price_target"))
        if amount is None or not currency or price_target is None:
            continue
        candidates.append((abs(price_target - target_value), price_target, amount, currency))
    if not candidates:
        return None
    _, price_target, amount, currency = min(candidates, key=lambda item: (item[0], item[1], item[2], item[3]))
    return {
        "amount": amount,
        "currency": currency,
        "price_target": price_target,
    }


def _base_market_currency_groups(lots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for lot in lots:
        amount = _to_float(lot.get("price_amount"))
        currency = str(lot.get("price_currency") or "").strip()
        if amount is None or not currency:
            continue
        group = grouped.setdefault(currency, {"currency": currency, "amounts": [], "targets": []})
        group["amounts"].append(amount)
        target_value = _to_float(lot.get("price_target"))
        if target_value is not None:
            group["targets"].append(target_value)

    rows: list[dict[str, Any]] = []
    for group in grouped.values():
        amounts = sorted(group["amounts"])
        targets = sorted(group["targets"])
        rows.append(
            {
                "currency": group["currency"],
                "count": len(amounts),
                "low_amount": amounts[0],
                "median_amount": statistics.median(amounts),
                "low_target": targets[0] if targets else None,
                "median_target": statistics.median(targets) if targets else None,
            }
        )
    rows.sort(
        key=lambda row: (
            0 if row.get("low_target") is not None else 1,
            row.get("low_target") if row.get("low_target") is not None else float("inf"),
            -int(row.get("count") or 0),
            str(row.get("currency") or ""),
        )
    )
    return rows[:8]


def _base_market_sample_lots(clean_lots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "id": lot.get("id"),
            "seller": lot.get("seller"),
            "stash": lot.get("stash"),
            "indexed": lot.get("indexed"),
            "listed_age_seconds": lot.get("listed_age_seconds"),
            "listed_age_days": lot.get("listed_age_days"),
            "stale": lot.get("stale"),
            "high_demand_age": lot.get("high_demand_age"),
            "item_level": lot.get("item_level"),
            "price_amount": lot.get("price_amount"),
            "price_currency": lot.get("price_currency"),
            "price_target": lot.get("price_target"),
        }
        for lot in sorted(clean_lots, key=_base_market_lot_sort_key)[:6]
    ]


def _base_market_row_from_base(base: dict[str, Any], min_ilvl: int | None = None) -> dict[str, Any]:
    query_type = str(base.get("type") or base.get("query_type") or base.get("type_ru") or "").strip()
    text = base.get("type") or query_type
    text_ru = base.get("type_ru") or ITEM_BASE_RU.get(str(base.get("type") or "")) or query_type
    icon_key = base.get("icon_key") or _item_base_icon_key(str(base.get("category") or ""), str(base.get("category_label") or ""), query_type)
    return {
        "id": base.get("id") or _base_market_item_id(query_type),
        "type": text,
        "type_ru": text_ru,
        "text": text,
        "text_ru": text_ru,
        "query_type": query_type,
        "category": base.get("category") or "",
        "category_label": base.get("category_label") or "",
        "category_label_ru": base.get("category_label_ru") or _item_base_category_ru(str(base.get("category") or ""), str(base.get("category_label") or "")),
        "base_class": base.get("base_class") or "",
        "base_class_label": base.get("base_class_label") or "",
        "base_class_label_ru": base.get("base_class_label_ru") or "",
        "market_priority": _item_base_market_priority(base),
        "icon_key": icon_key,
        "image": base.get("image") or _item_base_generated_icon_url(str(icon_key)),
        "basis": "normal-rarity clean base without explicit/rune/desecrated affixes",
        "basis_ru": "обычная чистая основа без явных, рунных и оскверненных свойств",
        "min_ilvl": min_ilvl,
    }


def _manual_item_base_market_base(q: str) -> dict[str, Any]:
    query_type = q.strip()
    return {
        "id": _base_market_item_id(query_type),
        "type": query_type,
        "type_ru": query_type,
        "query_type": query_type,
        "category": "manual",
        "category_label": "Manual search",
        "category_label_ru": "Ручной поиск",
        "icon_key": "base",
        "image": _item_base_generated_icon_url("base"),
    }


def _base_market_row_from_stored_id(item_id: str, min_ilvl: int | None = None) -> dict[str, Any]:
    slug = str(item_id or "").removeprefix("base:").strip()
    label = slug.replace("-", " ").strip() or slug or "unknown"
    return {
        "id": item_id or _base_market_item_id(label),
        "text": label.title() if label.isascii() else label,
        "text_ru": label,
        "query_type": label,
        "category": "stored",
        "category_label": "Stored snapshot",
        "category_label_ru": "Сохраненный снимок",
        "icon_key": "base",
        "image": _item_base_generated_icon_url("base"),
        "basis": "stored clean normal bases, price chart uses low market",
        "basis_ru": "сохраненные чистые обычные основы, график использует низ рынка",
        "min_ilvl": min_ilvl,
        "total_scope": "stored_snapshot",
    }


_ITEM_BASE_CATALOG_MERGE_FIELDS = {
    "text",
    "text_ru",
    "type",
    "type_ru",
    "query_type",
    "category",
    "category_label",
    "category_label_ru",
    "base_class",
    "base_class_label",
    "base_class_label_ru",
    "icon_key",
    "image",
    "basis",
    "basis_ru",
}


def _merge_item_base_catalog_row(base_row: dict[str, Any], row: dict[str, Any]) -> dict[str, Any]:
    cleaned_row = {
        key: value
        for key, value in row.items()
        if key not in _ITEM_BASE_CATALOG_MERGE_FIELDS or str(value or "").strip()
    }
    enriched = {**base_row, **cleaned_row}
    if not str(enriched.get("type_ru") or "").strip():
        enriched["type_ru"] = enriched.get("text_ru") or enriched.get("text") or enriched.get("query_type")
    if not str(enriched.get("text_ru") or "").strip():
        enriched["text_ru"] = enriched.get("type_ru") or enriched.get("text") or enriched.get("query_type")
    return enriched


def _base_market_row_keys(row: dict[str, Any]) -> set[str]:
    return {
        key
        for key in (
            _lookup_text_key(row.get("text")),
            _lookup_text_key(row.get("text_ru")),
            _lookup_text_key(row.get("query_type")),
        )
        if key
    }


def _base_market_keys(row: dict[str, Any]) -> set[str]:
    keys = _base_market_row_keys(row)
    item_id = str(row.get("id") or "")
    if item_id:
        keys.add(item_id)
    return keys


def _base_market_base_keys(base: dict[str, Any]) -> set[str]:
    return _base_market_keys(_base_market_row_from_base(base))


def _item_base_market_row_has_high_demand(row: dict[str, Any]) -> bool:
    recent_count = _to_int(row.get("recent_listing_count")) or 0
    return bool(row.get("high_demand")) or bool(row.get("recent_high_demand")) or recent_count >= MARKET_LISTING_HIGH_DEMAND_COUNT


def _item_base_market_row_has_weak_activity(row: dict[str, Any]) -> bool:
    if bool(row.get("high_demand")) or bool(row.get("recent_high_demand")):
        return False
    return bool(row.get("weak_activity"))


def _item_base_market_recent_demand_map(
    *,
    league: str,
    target: str,
    status: str,
    item_ids: set[str] | None = None,
    now_ts: float | None = None,
    limit: int = ITEM_BASE_MARKET_RECENT_DEMAND_HISTORY_LIMIT,
) -> dict[str, dict[str, Any]]:
    now = time.time() if now_ts is None else now_ts
    cutoff = now - ITEM_BASE_MARKET_RECENT_DEMAND_WINDOW_SECONDS
    allowed_ids = {str(item_id) for item_id in item_ids or set() if str(item_id)}
    statuses = [status or ITEM_BASE_MARKET_DEFAULT_STATUS]
    if statuses[0] != "any":
        statuses.append("any")
    demand_by_id: dict[str, dict[str, Any]] = {}
    for history_status in statuses:
        for snapshot in read_market_history(
            limit=limit,
            league=league,
            category=ITEM_BASE_MARKET_CATEGORY,
            target=target,
            status=history_status,
        ):
            snapshot_ts = _to_float(snapshot.get("created_ts")) or 0.0
            if snapshot_ts <= 0 or snapshot_ts < cutoff:
                continue
            for row in snapshot.get("rows") or []:
                item_id = str(row.get("id") or "").strip()
                if not item_id or (allowed_ids and item_id not in allowed_ids):
                    continue
                recent_count = _to_int(row.get("recent_listing_count")) or 0
                if not (bool(row.get("high_demand")) or recent_count >= MARKET_LISTING_HIGH_DEMAND_COUNT):
                    continue
                current = demand_by_id.get(item_id)
                if current and (_to_float(current.get("recent_high_demand_created_ts")) or 0.0) >= snapshot_ts:
                    continue
                demand_by_id[item_id] = {
                    "recent_high_demand": True,
                    "recent_high_demand_created_ts": snapshot_ts,
                    "recent_high_demand_age_seconds": max(0.0, now - snapshot_ts),
                    "recent_high_demand_count": recent_count,
                    "recent_high_demand_threshold": MARKET_LISTING_HIGH_DEMAND_COUNT,
                    "recent_high_demand_window_seconds": ITEM_BASE_MARKET_RECENT_DEMAND_WINDOW_SECONDS,
                    "demand_trigger": "recent_high_demand",
                }
    return demand_by_id


def _enrich_item_base_market_recent_demand_rows(
    rows: list[dict[str, Any]],
    recent_demand_by_id: dict[str, dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    if not recent_demand_by_id:
        return rows
    enriched_rows: list[dict[str, Any]] = []
    for row in rows:
        item_id = str(row.get("id") or "").strip()
        demand_fields = recent_demand_by_id.get(item_id)
        if not demand_fields:
            enriched_rows.append(row)
            continue
        enriched = {**row, **demand_fields}
        if not bool(row.get("high_demand")) and bool(row.get("weak_activity")):
            enriched["weak_activity_suppressed_by_recent_demand"] = True
        if not bool(row.get("high_demand")):
            enriched["weak_activity"] = False
        enriched_rows.append(enriched)
    return enriched_rows


def _item_base_market_priority_bases(
    bases: list[dict[str, Any]],
    previous_rows: list[dict[str, Any]],
    limit: int = ITEM_BASE_MARKET_PRIORITY_RECHECK_LIMIT,
    target: str = "exalted",
) -> list[dict[str, Any]]:
    if not bases or not previous_rows or limit <= 0:
        return []
    expensive_rows = sorted(
        [
            row
            for row in previous_rows
            if (_item_base_market_row_exalted_price(row, target=target) or 0.0) >= ITEM_BASE_MARKET_REFRESH_MIN_EXALTED
        ],
        key=lambda row: _item_base_market_row_exalted_price(row, target=target) or 0.0,
        reverse=True,
    )
    priority_rows = sorted(
        [
            row
            for row in previous_rows
            if _item_base_market_row_has_high_demand(row) and not _item_base_market_row_is_low_price(row, target=target)
        ],
        key=lambda row: (_to_int(row.get("recent_listing_count")) or 0, _to_int(row.get("clean_count")) or 0),
        reverse=True,
    )
    weak_rows = sorted(
        [
            row
            for row in previous_rows
            if _item_base_market_row_has_weak_activity(row) and not _item_base_market_row_is_low_price(row, target=target)
        ],
        key=lambda row: (_to_int(row.get("stale_count")) or 0, _to_int(row.get("weak_activity_observed_count")) or 0),
        reverse=True,
    )
    selected: list[dict[str, Any]] = []
    selected_ids: set[int] = set()
    for row in [*expensive_rows, *priority_rows, *weak_rows]:
        row_keys = _base_market_keys(row)
        if not row_keys:
            continue
        for base in bases:
            if id(base) in selected_ids:
                continue
            if _base_market_base_keys(base) & row_keys:
                selected.append(base)
                selected_ids.add(id(base))
                break
        if len(selected) >= limit:
            break
    return selected


def _exalted_currency_key(value: Any) -> bool:
    return _lookup_text_key(value) in {"exalted", "exalted orb", "сфера возвышения"}


def _item_base_market_native_exalted_price(row: dict[str, Any]) -> float | None:
    for native_key in ("best_native", "optimal_native"):
        native = row.get(native_key)
        if isinstance(native, dict) and _exalted_currency_key(native.get("currency")):
            value = _to_float(native.get("amount"))
            if value is not None and value > 0:
                return value
    for group in row.get("price_currency_groups") or []:
        if not isinstance(group, dict) or not _exalted_currency_key(group.get("currency")):
            continue
        for price_key in ("low_amount", "median_amount"):
            value = _to_float(group.get(price_key))
            if value is not None and value > 0:
                return value
    for lot in row.get("sample_lots") or []:
        if not isinstance(lot, dict) or not _exalted_currency_key(lot.get("price_currency")):
            continue
        value = _to_float(lot.get("price_amount"))
        if value is not None and value > 0:
            return value
    return None


def _item_base_market_row_exalted_price(row: dict[str, Any], target: str = "exalted") -> float | None:
    native_price = _item_base_market_native_exalted_price(row)
    if native_price is not None:
        return native_price
    if _exalted_currency_key(target):
        return _item_base_market_row_target_price(row)
    return None


def _item_base_market_row_is_low_price(row: dict[str, Any], target: str = "exalted") -> bool:
    price = _item_base_market_row_exalted_price(row, target=target)
    return price is not None and price < ITEM_BASE_MARKET_REFRESH_MIN_EXALTED


def _item_base_market_low_priority_base_keys(
    previous_rows: list[dict[str, Any]],
    target: str = "exalted",
) -> set[str]:
    keys: set[str] = set()
    for row in previous_rows:
        if _item_base_market_row_is_low_price(row, target=target):
            keys.update(_base_market_keys(row))
    return keys


def _base_market_catalog_rows(catalog: dict[str, Any], min_ilvl: int | None = None) -> list[dict[str, Any]]:
    rows = []
    for base in catalog.get("bases") or []:
        rows.append(
            {
                **_base_market_row_from_base(base, min_ilvl=min_ilvl),
                **_base_market_stats([], 0),
                "total_scope": "catalog",
                "fetched_count": 0,
                "sample_lots": [],
            }
        )
    return rows


def _sort_item_base_market_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    priced_rows = [row for row in rows if _to_float(row.get("low")) is not None or _to_float(row.get("best")) is not None]
    unpriced_rows = [row for row in rows if row not in priced_rows]
    priced_rows.sort(key=lambda row: _to_float(row.get("low")) or _to_float(row.get("best")) or float("inf"))
    unpriced_rows.sort(key=lambda row: _lookup_text_key(row.get("text_ru") or row.get("text")))
    return priced_rows + unpriced_rows


def _item_base_market_confirmed_lot_count(row: dict[str, Any]) -> int:
    counts: list[int] = []
    sample_lots = row.get("sample_lots") or []
    if sample_lots:
        counts.append(len(sample_lots))
    for group in row.get("price_currency_groups") or []:
        value = _to_float(group.get("count"))
        if value is not None and value > 0:
            counts.append(int(value))
    for key in ("count", "clean_count", "offers"):
        value = _to_float(row.get(key))
        if value is not None and value > 0:
            counts.append(int(value))
    return max(counts, default=0)


def _item_base_market_row_has_evidence(row: dict[str, Any], min_lots: int = 1) -> bool:
    return _item_base_market_confirmed_lot_count(row) >= max(1, min_lots)


def _item_base_market_row_has_native_price_evidence(row: dict[str, Any]) -> bool:
    return bool(
        row.get("sample_lots")
        or row.get("best_native")
        or row.get("optimal_native")
        or row.get("price_currency_groups")
        or row.get("stored_price_evidence")
    )


def _visible_item_base_market_rows(
    rows: list[dict[str, Any]],
    min_lots: int = 1,
    hide_weak_activity: bool = False,
) -> list[dict[str, Any]]:
    return [
        row
        for row in rows
        if not (hide_weak_activity and _item_base_market_row_has_weak_activity(row))
        and _item_base_market_row_has_evidence(row, min_lots=min_lots)
        and _item_base_market_row_has_native_price_evidence(row)
    ]


def _item_base_market_min_visible_lots(q: str) -> int:
    return 1 if q.strip() else ITEM_BASE_MARKET_MIN_GENERAL_LOTS


def _normalize_item_base_market_price_trigger(value: Any) -> str:
    trigger = str(value or "").strip().lower()
    return trigger if trigger in {"above", "below"} else ""


def _item_base_market_row_target_price(row: dict[str, Any]) -> float | None:
    for key in ("low", "best", "median"):
        value = _to_float(row.get(key))
        if value is not None and value > 0:
            return value
    native = row.get("best_native")
    if isinstance(native, dict):
        value = _to_float(native.get("price_target"))
        if value is not None and value > 0:
            return value
    return None


async def _item_base_market_price_filter(
    *,
    league: str,
    target: str,
    price_trigger: str = "",
    price_value: float | None = None,
    price_currency: str = "",
) -> dict[str, Any]:
    trigger = _normalize_item_base_market_price_trigger(price_trigger)
    value = _to_float(price_value)
    if not trigger or value is None or value <= 0:
        return {"enabled": False}

    target_id = _currency_id(target) or str(target or "").strip()
    currency_id = _currency_id(price_currency) or target_id
    target_value = value
    error = ""
    if currency_id != target_id:
        _, rates = await _currency_rates_for_target(league, target, status="any")
        rate = _to_float(rates.get(currency_id) or rates.get(str(price_currency or "")))
        if rate is None or rate <= 0:
            target_value = None
            error = f"Нет сохраненного курса для {currency_id} -> {target_id}"
        else:
            target_value = value * rate

    return {
        "enabled": True,
        "trigger": trigger,
        "value": value,
        "currency": currency_id,
        "target": target_id,
        "target_value": target_value,
        "error": error,
    }


def _filter_item_base_market_rows_by_price(
    rows: list[dict[str, Any]],
    price_filter: dict[str, Any],
) -> list[dict[str, Any]]:
    if not price_filter.get("enabled"):
        return list(rows)
    threshold = _to_float(price_filter.get("target_value"))
    if threshold is None or threshold <= 0:
        return []
    trigger = _normalize_item_base_market_price_trigger(price_filter.get("trigger"))
    if not trigger:
        return list(rows)

    filtered = []
    for row in rows:
        price = _item_base_market_row_target_price(row)
        if price is None:
            continue
        if trigger == "below" and price <= threshold:
            filtered.append(row)
        elif trigger == "above" and price >= threshold:
            filtered.append(row)
    return filtered


def _apply_item_base_market_price_filter(
    payload: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    limit: int,
    price_filter: dict[str, Any],
) -> dict[str, Any]:
    rows = _filter_item_base_market_rows_by_price(rows, price_filter)
    payload["rows"] = rows[:limit]
    payload["matched_total"] = len(rows)
    payload["priced_total"] = sum(1 for row in rows if _item_base_market_row_target_price(row) is not None)
    if price_filter.get("enabled"):
        payload["price_filter"] = price_filter
    else:
        payload.pop("price_filter", None)
    return payload


def _merge_item_base_market_rows(
    catalog: dict[str, Any],
    market_rows: list[dict[str, Any]],
    min_ilvl: int | None = None,
) -> list[dict[str, Any]]:
    market_by_key: dict[str, dict[str, Any]] = {}
    for row in market_rows:
        keys = _base_market_row_keys(row)
        item_id = str(row.get("id") or "")
        if item_id:
            keys.add(item_id)
        for key in keys:
            market_by_key.setdefault(key, row)

    merged: list[dict[str, Any]] = []
    consumed: set[int] = set()
    for base_row in _base_market_catalog_rows(catalog, min_ilvl=min_ilvl):
        keys = _base_market_row_keys(base_row)
        item_id = str(base_row.get("id") or "")
        if item_id:
            keys.add(item_id)
        market_row = next((market_by_key[key] for key in keys if key in market_by_key), None)
        if market_row:
            consumed.add(id(market_row))
            merged_row = {
                **base_row,
                **{key: value for key, value in market_row.items() if value not in (None, "", [])},
                "id": base_row.get("id") or market_row.get("id"),
                "text": base_row.get("text") or market_row.get("text"),
                "text_ru": base_row.get("text_ru") or market_row.get("text_ru"),
                "query_type": base_row.get("query_type") or market_row.get("query_type"),
                "category": base_row.get("category") or market_row.get("category"),
                "category_label": base_row.get("category_label") or market_row.get("category_label"),
                "category_label_ru": base_row.get("category_label_ru") or market_row.get("category_label_ru"),
                "icon_key": base_row.get("icon_key") or market_row.get("icon_key"),
                "image": market_row.get("image") or base_row.get("image"),
            }
            if "min_ilvl" in market_row:
                # An explicit unknown threshold must not be promoted by catalog metadata.
                merged_row["min_ilvl"] = market_row["min_ilvl"]
            merged.append(merged_row)
        else:
            merged.append(base_row)

    for row in market_rows:
        if id(row) not in consumed:
            merged.append(row)
    return _sort_item_base_market_rows(merged)


def _bounded_item_base_sample_limit(sample_limit: int | None = None) -> int:
    value = sample_limit if isinstance(sample_limit, int) and sample_limit > 0 else ITEM_BASE_MARKET_DEFAULT_SAMPLE_LIMIT
    return max(ITEM_BASE_MARKET_FETCH_LIMIT, min(value, ITEM_BASE_MARKET_MAX_SAMPLE_LIMIT))


def _item_base_fetch_limit(fetch_limit: int | None = None) -> int:
    value = fetch_limit if isinstance(fetch_limit, int) and fetch_limit > 0 else ITEM_BASE_MARKET_DEFAULT_SAMPLE_LIMIT
    return max(1, min(value, ITEM_BASE_MARKET_MAX_SAMPLE_LIMIT))


def _bounded_item_base_market_limit(limit: int | None = None) -> int:
    if not isinstance(limit, int) or limit <= 0:
        return ITEM_BASE_MARKET_MAX_BASES
    return max(1, min(limit, ITEM_BASE_MARKET_MAX_BASES))


def _item_base_market_cache_key(
    league: str,
    target: str,
    status: str,
    q: str,
    limit: int,
    min_ilvl: int | None,
) -> tuple[Any, ...]:
    return (league, target, status, q.strip().lower(), limit, min_ilvl)


def _item_base_market_exact_cache_key(
    league: str,
    target: str,
    status: str,
    q: str,
    min_ilvl: int | None,
) -> tuple[Any, ...]:
    return _item_base_market_cache_key(league, target, status, q, ITEM_BASE_MARKET_MAX_BASES, min_ilvl)


def _item_base_market_job_key(
    league: str,
    target: str,
    status: str,
    q: str,
    min_ilvl: int | None,
    sample_limit: int | None = None,
) -> tuple[Any, ...]:
    if not q.strip():
        cursor_key = _item_base_market_scan_cursor_key(league, target, status, min_ilvl)
        return (_item_base_market_scan_checkpoint_key(cursor_key),)
    return (
        league,
        target,
        status,
        q.strip().lower(),
        min_ilvl,
        _bounded_item_base_sample_limit(sample_limit),
    )


def _item_base_market_scan_cursor_key(
    league: str,
    target: str,
    status: str,
    min_ilvl: int | None,
) -> tuple[Any, ...]:
    return (league, target, status, min_ilvl)


def _item_base_market_scan_checkpoint_key(cursor_key: tuple[Any, ...]) -> str:
    return SQLiteCacheManager.get_dict_key("item-base-market-scan", ITEM_BASE_MARKET_SCAN_CHECKPOINT_VERSION, *cursor_key)


def _merge_item_base_market_scan_rows(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    row_keys: list[set[str]] = []
    active: list[bool] = []
    key_owner: dict[str, int] = {}
    for group in groups:
        for row in group:
            keys = _base_market_row_keys(row)
            superseded_indices = {key_owner[key] for key in keys if key in key_owner}
            for index in superseded_indices:
                if not active[index]:
                    continue
                active[index] = False
                for old_key in row_keys[index]:
                    if key_owner.get(old_key) == index:
                        del key_owner[old_key]
            index = len(rows)
            rows.append(row)
            row_keys.append(keys)
            active.append(True)
            for key in keys:
                key_owner[key] = index
    return [row for row, is_active in zip(rows, active) if is_active][-ITEM_BASE_MARKET_SCAN_LIMIT:]


def _item_base_market_scan_catalog_fingerprint(bases: list[dict[str, Any]]) -> str:
    identity = [
        [
            str(base.get("id") or ""),
            str(base.get("query_type") or base.get("type") or ""),
            str(base.get("base_class") or ""),
        ]
        for base in bases
    ]
    payload = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _item_base_market_scan_checkpoint(
    cursor_key: tuple[Any, ...],
    *,
    fingerprint: str,
    base_count: int,
) -> dict[str, Any] | None:
    try:
        saved = SQLiteCacheManager.get(_item_base_market_scan_checkpoint_key(cursor_key))
    except Exception:
        return None
    if not isinstance(saved, dict):
        return None
    if saved.get("version") != ITEM_BASE_MARKET_SCAN_CHECKPOINT_VERSION or saved.get("fingerprint") != fingerprint:
        return None
    try:
        cursor = int(saved.get("cursor", 0))
    except (TypeError, ValueError):
        return None
    if not 0 <= cursor < max(1, base_count):
        return None
    pending = saved.get("pending")
    if not isinstance(pending, list) or len(pending) > ITEM_BASE_MARKET_SCAN_LIMIT:
        return None
    normalized_pending: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in pending:
        if not isinstance(item, dict):
            return None
        base_id = str(item.get("id") or "")
        if not base_id or base_id in seen:
            return None
        seen.add(base_id)
        descriptor = {"id": base_id, "priority": bool(item.get("priority"))}
        if item.get("deferred") is True:
            descriptor["deferred"] = True
        normalized_pending.append(descriptor)
    partial_rows = saved.get("partial_rows")
    if not isinstance(partial_rows, list) or len(partial_rows) > ITEM_BASE_MARKET_SCAN_LIMIT:
        return None
    if any(not isinstance(row, dict) for row in partial_rows):
        return None
    retry_at = _to_float(saved.get("retry_at"))
    cooldowns = saved.get("cooldowns") or {}
    # В старой очереди уже могли перенести основы в хвост без отметки deferred.
    # Их порядок запроса сохраняем, а следующую обычную партию начнём с других основ.
    legacy_normal = saved.get("legacy_normal", [])
    if "cooldowns" not in saved:
        legacy_normal = [item["id"] for item in normalized_pending if not item["priority"]]
    now = time.time()
    return {
        "version": ITEM_BASE_MARKET_SCAN_CHECKPOINT_VERSION,
        "fingerprint": fingerprint,
        "cursor": cursor,
        "pending": normalized_pending,
        "legacy_normal": [item for item in legacy_normal if isinstance(item, str)] if isinstance(legacy_normal, list) else [],
        "cooldowns": {
            base_id: until for base_id, until in cooldowns.items()
            if isinstance(until, (float, int)) and until > now
        } if isinstance(cooldowns, dict) else {},
        "retry_at": retry_at,
        "partial_rows": partial_rows,
    }


def _item_base_market_scan_retry_at(cursor_key: tuple[Any, ...]) -> float | None:
    try:
        saved = SQLiteCacheManager.get(_item_base_market_scan_checkpoint_key(cursor_key))
    except Exception:
        return None
    if not isinstance(saved, dict) or saved.get("version") != ITEM_BASE_MARKET_SCAN_CHECKPOINT_VERSION:
        return None
    return _to_float(saved.get("retry_at"))


def _save_item_base_market_scan_checkpoint(
    cursor_key: tuple[Any, ...],
    *,
    fingerprint: str,
    cursor: int,
    pending: list[dict[str, Any]],
    retry_at: float | None = None,
    partial_rows: list[dict[str, Any]] | None = None,
    cooldowns: dict[str, float] | None = None,
    legacy_normal: list[str] | None = None,
) -> None:
    payload = {
        "version": ITEM_BASE_MARKET_SCAN_CHECKPOINT_VERSION,
        "fingerprint": fingerprint,
        "cursor": max(0, int(cursor)),
        "retry_at": _to_float(retry_at),
        "pending": [
            dict(item)
            for item in pending[:ITEM_BASE_MARKET_SCAN_LIMIT]
            if item.get("id")
        ],
        "cooldowns": cooldowns or {},
        "legacy_normal": legacy_normal or [],
        "partial_rows": [
            row
            for row in (partial_rows or [])[:ITEM_BASE_MARKET_SCAN_LIMIT]
            if isinstance(row, dict) and _item_base_market_row_has_evidence(row)
        ],
    }
    try:
        SQLiteCacheManager.set(
            _item_base_market_scan_checkpoint_key(cursor_key),
            payload,
            ttl=ITEM_BASE_MARKET_SCAN_CHECKPOINT_TTL,
        )
    except Exception:
        return


def _item_base_market_job_is_owner(key: tuple[Any, ...], job: dict[str, Any], owner_token: str) -> bool:
    return ITEM_BASE_MARKET_JOBS.get(key) is job and job.get("owner_token") == owner_token


def _item_base_market_scan_batch(
    bases: list[dict[str, Any]],
    cursor_key: tuple[Any, ...],
    priority_bases: list[dict[str, Any]] | None = None,
    deprioritized_keys: set[str] | None = None,
) -> tuple[list[dict[str, Any]], int, int, int, int]:
    if not bases:
        return [], 0, 0, 0, 0
    start = ITEM_BASE_MARKET_SCAN_CURSORS.get(cursor_key, 0) % len(bases)
    batch_size = _item_base_market_scan_batch_size(bases, start)
    return _item_base_market_scan_batch_from_priority(
        bases,
        start,
        batch_size,
        priority_bases,
        deprioritized_keys=deprioritized_keys,
    )


def _item_base_market_fast_scan_limit(bases: list[dict[str, Any]]) -> int:
    for index, base in enumerate(bases):
        if _item_base_market_priority(base) > ITEM_BASE_MARKET_FAST_SCAN_MAX_PRIORITY:
            return index
    return len(bases)


def _item_base_market_scan_batch_size(bases: list[dict[str, Any]], start: int) -> int:
    if not bases:
        return 0
    fast_scan_limit = _item_base_market_fast_scan_limit(bases)
    configured_size = ITEM_BASE_MARKET_PRIORITY_SCAN_BATCH_SIZE if start < fast_scan_limit else ITEM_BASE_MARKET_SCAN_BATCH_SIZE
    return max(1, min(configured_size, len(bases), ITEM_BASE_MARKET_SCAN_LIMIT))


def _item_base_market_scan_batch_from_priority(
    bases: list[dict[str, Any]],
    start: int,
    batch_size: int,
    priority_bases: list[dict[str, Any]] | None = None,
    deprioritized_keys: set[str] | None = None,
) -> tuple[list[dict[str, Any]], int, int, int, int]:
    priority_selected: list[dict[str, Any]] = []
    priority_keys: set[str] = set()
    for base in priority_bases or []:
        if len(priority_selected) >= batch_size:
            break
        keys = _base_market_base_keys(base)
        if not keys or priority_keys & keys:
            continue
        priority_selected.append(base)
        priority_keys.update(keys)

    remaining = max(0, batch_size - len(priority_selected))
    normal_selected: list[dict[str, Any]] = []
    normal_keys: set[str] = set()
    next_position = start
    deprioritized_keys = deprioritized_keys or set()

    # После первичной оценки основы дешевле порога исключаются из повторных
    # фоновых запросов. Неоценённые основы не входят в deprioritized_keys и
    # продолжают участвовать в обходе до получения первой цены.
    def select_normal() -> None:
        nonlocal next_position
        if remaining <= 0 or len(normal_selected) >= remaining:
            return
        position = start
        examined = 0
        while examined < len(bases) and len(normal_selected) < remaining:
            base = bases[position]
            position = (position + 1) % len(bases)
            examined += 1
            keys = _base_market_base_keys(base)
            if keys & priority_keys or keys & normal_keys or keys & deprioritized_keys:
                continue
            normal_selected.append(base)
            normal_keys.update(keys)
            next_position = position

    select_normal()
    selected = [*priority_selected, *normal_selected]
    return selected, start, next_position, len(priority_selected), len(normal_selected)


def _advance_item_base_market_scan_cursor(cursor_key: tuple[Any, ...] | None, next_position: int | None) -> None:
    if cursor_key is None or next_position is None:
        return
    ITEM_BASE_MARKET_SCAN_CURSORS[cursor_key] = max(0, next_position)


def _item_base_market_job_is_stale(job: dict[str, Any], now: float) -> bool:
    if job.get("status") not in {"queued", "running"}:
        return False
    updated_ts = _to_float(job.get("updated_ts")) or _to_float(job.get("created_ts")) or now
    return now - updated_ts > ITEM_BASE_MARKET_STALE_JOB_SECONDS


def _retry_after_from_error(error_text: str | None) -> int | None:
    text = str(error_text or "")
    match = re.search(r"retry after\s+(\d+)s", text, flags=re.IGNORECASE)
    if not match:
        return 60 if "429" in text or "too many requests" in text.lower() or "rate limited" in text.lower() else None
    try:
        return int(match.group(1))
    except ValueError:
        return 60


def _item_base_market_job_view(job: dict[str, Any] | None) -> dict[str, Any] | None:
    if not job:
        return None
    allowed = {
        "id",
        "status",
        "created_ts",
        "updated_ts",
        "retry_at",
        "retry_after",
        "attempts",
        "sample_limit",
        "total",
        "base_total",
        "catalog_total",
        "scan_start",
        "scan_next",
        "scan_batch_size",
        "fast_scan_limit",
        "priority_recheck_count",
        "selected_count",
        "processed_count",
        "fetched_count",
        "clean_count",
        "error",
    }
    view = {key: value for key, value in job.items() if key in allowed}
    if view.get("status") == "rate_limited" and view.get("retry_at"):
        view["retry_after"] = max(0, math.ceil(view["retry_at"] - time.time()))
    return view


def _item_base_market_payload_has_prices(payload: dict[str, Any]) -> bool:
    return any(
        _to_float(row.get("low")) is not None
        or _to_float(row.get("best")) is not None
        or bool(row.get("best_native"))
        for row in payload.get("rows") or []
    )


def _item_base_market_payload_is_error_only(payload: dict[str, Any]) -> bool:
    rows = payload.get("rows") or []
    errors = payload.get("errors") or []
    return not _item_base_market_payload_has_prices(payload) and (bool(errors) or any(row.get("error") for row in rows))


ITEM_BASE_MARKET_INCOMPLETE_JOB_STATUSES = {"queued", "running", "rate_limited"}


def _item_base_market_payload_is_incomplete_background_result(payload: dict[str, Any], q: str) -> bool:
    if q.strip():
        return False
    refresh_job = payload.get("refresh_job") or {}
    status = str(refresh_job.get("status") or "")
    return status in ITEM_BASE_MARKET_INCOMPLETE_JOB_STATUSES


def _item_base_market_rows_matching_min_ilvl(
    rows: list[dict[str, Any]],
    min_ilvl: int | None,
) -> list[dict[str, Any]]:
    if min_ilvl is None:
        return list(rows)
    matching_rows = []
    for row in rows:
        sample_lots = [lot for lot in row.get("sample_lots") or [] if isinstance(lot, dict)]
        lots_with_level = [lot for lot in sample_lots if _to_int(lot.get("item_level")) is not None]
        if lots_with_level:
            filtered_lots = [lot for lot in lots_with_level if (_to_int(lot.get("item_level")) or 0) >= min_ilvl]
            if not filtered_lots:
                continue
            filtered_row = {
                **row,
                **_base_market_stats(
                    filtered_lots,
                    _to_int(row.get("fetched_count")) or _to_int(row.get("raw_count")) or len(sample_lots),
                    _to_int(row.get("stale_count")) or 0,
                ),
                "sample_lots": _base_market_sample_lots(filtered_lots),
                "min_ilvl": min_ilvl,
            }
            matching_rows.append(filtered_row)
            continue

        row_min_ilvl = _to_int(row.get("min_ilvl"))
        if row_min_ilvl is None or row_min_ilvl < min_ilvl:
            continue
        matching_rows.append(row)
    return matching_rows


async def _enrich_stored_item_base_market_rows(
    rows: list[dict[str, Any]],
    min_ilvl: int | None = None,
    stored_source: str = "",
) -> list[dict[str, Any]]:
    if not rows:
        return []
    try:
        catalog = await asyncio.wait_for(get_item_base_catalog(q="", limit=1000), timeout=5)
        bases = catalog.get("bases") or []
    except Exception:
        bases = _item_base_fallback_catalog()

    rows_by_id: dict[str, dict[str, Any]] = {}
    rows_by_key: dict[str, dict[str, Any]] = {}
    for base in bases:
        base_row = _base_market_row_from_base(base, min_ilvl=min_ilvl)
        if base_row.get("id"):
            rows_by_id[str(base_row["id"])] = base_row
        for key in _base_market_keys(base_row):
            rows_by_key.setdefault(key, base_row)

    enriched_rows = []
    for row in rows:
        item_id = str(row.get("id") or "")
        stored_row = _base_market_row_from_stored_id(item_id, min_ilvl=min_ilvl)
        stored_keys = _base_market_keys(stored_row)
        for key in _base_market_keys(row):
            stored_keys.add(key)
        base_row = rows_by_id.get(item_id) or next((rows_by_key[key] for key in stored_keys if key in rows_by_key), None)
        matched_catalog = base_row is not None
        if base_row is None:
            base_row = stored_row
        enriched = _merge_item_base_catalog_row(base_row, row)
        if min_ilvl is not None and "min_ilvl" not in row:
            enriched["min_ilvl"] = None
        enriched.setdefault("total_scope", "stored_snapshot")
        if _to_float(enriched.get("low")) is None:
            low = _to_float(row.get("best")) or _to_float(row.get("median"))
            if low is not None:
                enriched["low"] = low
        if _to_float(enriched.get("market_median")) is None:
            median = _to_float(row.get("median")) or _to_float(row.get("best"))
            if median is not None:
                enriched["market_median"] = median
        source_text = str(row.get("stored_source") or stored_source).lower()
        if (
            "trade2/search+fetch" in source_text
            and "exact" not in source_text
            and _to_float(enriched.get("low")) is not None
            and ((_to_float(enriched.get("volume")) or 0) > 0 or (_to_int(enriched.get("offers")) or 0) > 0)
            and ("overview" not in source_text or matched_catalog)
        ):
            enriched["stored_price_evidence"] = True
            stored_count = _to_int(enriched.get("offers")) or _to_int(enriched.get("volume"))
            if stored_count:
                for count_key in ("count", "clean_count", "raw_count", "fetched_count"):
                    if not (_to_int(enriched.get(count_key)) or 0):
                        enriched[count_key] = stored_count
        enriched_rows.append(enriched)
    return enriched_rows


def _read_item_base_market_history_snapshot(
    *,
    league: str,
    target: str,
    status: str,
    limit: int = 1500,
) -> dict[str, Any] | None:
    snapshots = read_history(
        limit=limit,
        league=league,
        category=ITEM_BASE_MARKET_CATEGORY,
        target=target,
        status=status,
    )
    if not snapshots:
        return None

    rows_by_id: dict[str, dict[str, Any]] = {}
    row_source_rank_by_id: dict[str, int] = {}
    created_ts = 0.0
    accepted_snapshots = 0
    query_ids: list[Any] = []
    errors: list[Any] = []
    for snapshot in snapshots:
        source = str(snapshot.get("source") or "")
        source_lc = source.lower()
        if "trade2/search+fetch" not in source_lc or "exact" in source_lc:
            continue
        source_rank = 0 if "rough" in source_lc else 1
        accepted_snapshots += 1
        created_ts = max(created_ts, _to_float(snapshot.get("created_ts")) or 0.0)
        for query_id in snapshot.get("query_ids") or []:
            if query_id not in query_ids:
                query_ids.append(query_id)
        for error in snapshot.get("errors") or []:
            if error not in errors:
                errors.append(error)
        for row in snapshot.get("rows") or []:
            item_id = str(row.get("id") or "").strip()
            if not item_id:
                continue
            current_rank = row_source_rank_by_id.get(item_id)
            if current_rank is None or source_rank < current_rank:
                rows_by_id[item_id] = {
                    **dict(row),
                    "stored_source": source,
                    "stored_created_ts": _to_float(snapshot.get("created_ts")),
                }
                row_source_rank_by_id[item_id] = source_rank

    if not rows_by_id:
        return None
    return {
        "schema_version": "poe2-item-base-market/v1",
        "created_ts": created_ts or time.time(),
        "league": league,
        "category": ITEM_BASE_MARKET_CATEGORY,
        "target": target,
        "status": status,
        "source": "trade2/search+fetch:rough+overview+history",
        "query_ids": query_ids,
        "errors": errors,
        "rows": list(rows_by_id.values()),
        "stored_history_snapshots": accepted_snapshots,
        "stored_history_rows": len(rows_by_id),
    }


def _item_base_market_can_reuse_previous_source(source: Any) -> bool:
    source_lc = str(source or "").lower()
    if "trade2/search+fetch" not in source_lc or "exact" in source_lc:
        return False
    if "history" in source_lc or "rough" in source_lc:
        return True
    return "overview" not in source_lc


async def _fetch_item_base_market_overview(
    league: str,
    target: str,
    status: str,
    rates: dict[str, float],
    min_ilvl: int | None = None,
) -> dict[str, Any]:
    market_search = await _post_search(
        league,
        _item_base_market_overview_query(status, min_ilvl=min_ilvl),
        api_base=ITEM_BASE_MARKET_TRADE2_BASE,
    )
    market_items = await _fetch_trade_items(
        market_search.get("result") or [],
        market_search.get("id") or "",
        limit=ITEM_BASE_MARKET_OVERVIEW_FETCH_LIMIT,
        api_base=ITEM_BASE_MARKET_TRADE2_BASE,
    )
    lots = [_normalize_item_listing(item) for item in market_items]
    grouped_raw: dict[str, list[dict[str, Any]]] = {}
    grouped_clean: dict[str, list[dict[str, Any]]] = {}
    grouped_stale: dict[str, int] = {}
    group_names: dict[str, str] = {}
    group_icons: dict[str, str] = {}
    for lot in lots:
        if not lot:
            continue
        base_name = _clean_trade_text(lot.get("base_type") or lot.get("type_line") or lot.get("display_name"))
        key = _lookup_text_key(base_name)
        if not key:
            continue
        grouped_raw.setdefault(key, []).append(lot)
        group_names.setdefault(key, base_name)
        if lot.get("icon"):
            group_icons.setdefault(key, lot["icon"])
        if _is_clean_item_base_lot(lot):
            if _is_stale_listing(lot):
                grouped_stale[key] = grouped_stale.get(key, 0) + 1
                continue
            priced_lot = _apply_target_price(lot, rates, target)
            grouped_clean.setdefault(key, []).append(priced_lot)

    rows_by_key = {}
    for key, clean_lots in grouped_clean.items():
        base_name = group_names.get(key) or key
        icon_key = _item_base_icon_key(base_type=base_name)
        row = {
            "id": _base_market_item_id(base_name),
            "text": base_name,
            "text_ru": ITEM_BASE_RU.get(base_name) or base_name,
            "query_type": base_name,
            "category": "market-overview",
            "category_label": "Market overview",
            "category_label_ru": "С рынка",
            "icon_key": icon_key,
            "image": group_icons.get(key) or _item_base_generated_icon_url(icon_key),
            "basis": "normal-rarity clean base without explicit/rune/desecrated affixes",
            "basis_ru": "обычная чистая основа без явных, рунных и оскверненных свойств",
            "min_ilvl": min_ilvl,
            "total_scope": "overview_sample",
            "overview_total": market_search.get("total") or len(lots),
            **_base_market_stats(
                clean_lots,
                raw_count=len(grouped_raw.get(key) or []),
                stale_count=grouped_stale.get(key, 0),
            ),
            "query_id": market_search.get("id"),
            "total": market_search.get("total") or len(lots),
            "sample_lots": _base_market_sample_lots(clean_lots),
        }
        rows_by_key[key] = row
    return {
        "query_id": market_search.get("id"),
        "total": market_search.get("total") or len(lots),
        "rows_by_key": rows_by_key,
    }


async def _fetch_item_base_market_row(
    league: str,
    base: dict[str, Any],
    target: str,
    status: str,
    rates: dict[str, float],
    min_ilvl: int | None = None,
    fetch_limit: int | None = None,
) -> dict[str, Any]:
    row = _base_market_row_from_base(base, min_ilvl=min_ilvl)
    query_type = str(row.get("query_type") or "").strip()
    if not query_type:
        return {
            **row,
            **_base_market_stats([], 0),
            "sample_lots": [],
            "error": "base type is empty",
            "total_scope": "exact",
            "fetched_count": 0,
        }
    try:
        market_search = await _post_search(
            league,
            _item_base_market_query(query_type, status, min_ilvl=min_ilvl),
            api_base=ITEM_BASE_MARKET_TRADE2_BASE,
        )
    except Exception as exc:
        return {
            **row,
            **_base_market_stats([], 0),
            "sample_lots": [],
            "error": str(exc),
            "total_scope": "exact",
            "fetched_count": 0,
        }
    try:
        market_items = await _fetch_trade_items(
            market_search.get("result") or [],
            market_search.get("id") or "",
            limit=_item_base_fetch_limit(fetch_limit),
            api_base=ITEM_BASE_MARKET_TRADE2_BASE,
        )
    except Exception as exc:
        return {
            **row,
            **_base_market_stats([], 0),
            "query_id": market_search.get("id"),
            "total": market_search.get("total") or len(market_search.get("result") or []),
            "total_scope": "exact",
            "fetched_count": 0,
            "sample_lots": [],
            "error": str(exc),
        }

    lots = [_normalize_item_listing(item) for item in market_items]
    clean_lots, stale_count = _fresh_clean_item_base_lots(lots, rates, target)
    local_icon = await _cache_item_base_listing_icon(row, clean_lots)
    stats = _base_market_stats(clean_lots, raw_count=len(lots), stale_count=stale_count)
    return {
        **row,
        **stats,
        "image": local_icon or row.get("image"),
        "query_id": market_search.get("id"),
        "total": market_search.get("total") or len(lots),
        "total_scope": "exact",
        "fetched_count": len(lots),
        "sample_lots": _base_market_sample_lots(clean_lots),
    }


def _base_market_row_from_search(
    base: dict[str, Any],
    market_search: dict[str, Any],
    min_ilvl: int | None = None,
) -> dict[str, Any]:
    row = _base_market_row_from_base(base, min_ilvl=min_ilvl)
    return {
        **row,
        **_base_market_stats([], 0),
        "query_id": market_search.get("id"),
        "total": market_search.get("total") or len(market_search.get("result") or []),
        "total_scope": "exact",
        "fetched_count": 0,
        "sample_lots": [],
    }


async def _fetch_item_base_market_row_from_search(
    base: dict[str, Any],
    market_search: dict[str, Any],
    target: str,
    rates: dict[str, float],
    min_ilvl: int | None = None,
    fetch_limit: int | None = None,
    rough: bool = False,
) -> dict[str, Any]:
    row = _base_market_row_from_base(base, min_ilvl=min_ilvl)
    try:
        market_items = await _fetch_trade_items(
            market_search.get("result") or [],
            market_search.get("id") or "",
            limit=_item_base_fetch_limit(fetch_limit),
            api_base=ITEM_BASE_MARKET_TRADE2_BASE,
            rough=rough,
        )
    except Exception as exc:
        return {
            **row,
            **_base_market_stats([], 0),
            "query_id": market_search.get("id"),
            "total": market_search.get("total") or len(market_search.get("result") or []),
            "total_scope": "exact",
            "fetched_count": 0,
            "sample_lots": [],
            "error": str(exc) or type(exc).__name__,
            "timed_out": isinstance(exc, (TimeoutError, httpx.TimeoutException)),
            "http_429": isinstance(exc, ItemBaseHTTP429Error),
        }

    lots = [_normalize_item_listing(item) for item in market_items]
    clean_lots, stale_count = _fresh_clean_item_base_lots(lots, rates, target)
    local_icon = await _cache_item_base_listing_icon(row, clean_lots)
    stats = _base_market_stats(clean_lots, raw_count=len(lots), stale_count=stale_count)
    return {
        **row,
        **stats,
        "image": local_icon or row.get("image"),
        "query_id": market_search.get("id"),
        "total": market_search.get("total") or len(lots),
        "total_scope": "exact",
        "fetched_count": len(lots),
        "sample_lots": _base_market_sample_lots(clean_lots),
    }


def _item_base_market_exact_result(
    *,
    league: str,
    target: str,
    status: str,
    q: str,
    limit: int,
    min_ilvl: int | None,
    catalog: dict[str, Any],
    rows: list[dict[str, Any]],
    errors: list[dict[str, Any]] | None = None,
    cached: bool = False,
    refresh_job: dict[str, Any] | None = None,
    source: str = "trade2/search+fetch:exact",
    stored: bool = False,
    recent_demand_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if recent_demand_by_id is None:
        recent_demand_by_id = _item_base_market_recent_demand_map(
            league=league,
            target=target,
            status=status,
            item_ids={str(row.get("id") or "") for row in rows},
        )
    rows = _enrich_item_base_market_recent_demand_rows(rows, recent_demand_by_id)
    visible_rows = _visible_item_base_market_rows(rows, min_lots=_item_base_market_min_visible_lots(q))
    priced_rows = [row for row in visible_rows if _to_float(row.get("low")) is not None or _to_float(row.get("best")) is not None or row.get("best_native")]
    query_ids = [row.get("query_id") for row in visible_rows if row.get("query_id")]
    return {
        "schema_version": "poe2-item-base-market/v1",
        "created_ts": time.time(),
        "league": league,
        "category": ITEM_BASE_MARKET_CATEGORY,
        "target": target,
        "status": status,
        "rows": visible_rows[:limit],
        "matched_total": len(visible_rows),
        "catalog_total": catalog.get("total") or len(rows),
        "priced_total": len(priced_rows),
        "basis": "normal rarity, clean item bases without explicit/rune/desecrated affixes; chart stores low market",
        "source": source,
        "catalog_source": catalog.get("source"),
        "query_ids": query_ids,
        "errors": errors or [],
        "cached": cached,
        "stored": stored,
        "refresh_job": _item_base_market_job_view(refresh_job),
    }


async def _item_base_market_exact_catalog(q: str) -> dict[str, Any]:
    catalog = await get_item_base_catalog(q=q, limit=ITEM_BASE_MARKET_MAX_BASES)
    if q and not catalog.get("bases"):
        catalog = {**catalog, "bases": [_manual_item_base_market_base(q)]}
    return catalog


def _item_base_market_pending_result(
    *,
    league: str,
    target: str,
    status: str,
    q: str,
    limit: int,
    min_ilvl: int | None,
    job: dict[str, Any],
    catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    bases = (catalog or {}).get("bases") or [_manual_item_base_market_base(q)]
    rows = []
    for base in bases[:limit]:
        row = _base_market_row_from_base(base, min_ilvl=min_ilvl)
        row.update(
            {
                **_base_market_stats([], 0),
                "total_scope": "exact" if q else "catalog",
                "total": job.get("total"),
                "fetched_count": job.get("fetched_count") or 0,
                "sample_lots": [],
                "refresh_status": job.get("status"),
                "error": job.get("error"),
            }
        )
        rows.append(row)
    return _item_base_market_exact_result(
        league=league,
        target=target,
        status=status,
        q=q,
        limit=limit,
        min_ilvl=min_ilvl,
        catalog=catalog or {"total": len(rows), "source": "pending"},
        rows=rows,
        errors=[],
        cached=False,
        refresh_job=job,
        source="trade2/search+fetch:exact" if q else "item-base-catalog:pending",
        stored=not bool(q),
    )


async def run_item_base_market_refresh_job(
    *,
    league: str,
    target: str,
    status: str,
    q: str,
    limit: int = ITEM_BASE_MARKET_MAX_BASES,
    min_ilvl: int | None = None,
    sample_limit: int | None = None,
    _owner_token: str | None = None,
) -> dict[str, Any]:
    q = q.strip()
    min_ilvl = _item_base_market_min_ilvl(min_ilvl)
    limit = _bounded_item_base_market_limit(limit)
    bounded_sample_limit = _bounded_item_base_sample_limit(sample_limit)
    key = _item_base_market_job_key(league, target, status, q, min_ilvl, bounded_sample_limit)
    job = ITEM_BASE_MARKET_JOBS.get(key)
    if _owner_token and (not job or job.get("owner_token") != _owner_token):
        return _cache_copy((job or {}).get("result") or {})
    if not job:
        now = time.time()
        job = {
            "id": "|".join(str(part) for part in key),
            "status": "queued",
            "created_ts": now,
            "updated_ts": now,
            "attempts": 0,
            "sample_limit": bounded_sample_limit,
            "total": None,
            "base_total": 0,
            "processed_count": 0,
            "fetched_count": 0,
            "clean_count": 0,
            "priority_recheck_count": 0,
            "error": None,
            "owner_token": _owner_token or uuid.uuid4().hex,
        }
        ITEM_BASE_MARKET_JOBS[key] = job
    if not job.get("owner_token"):
        job["owner_token"] = _owner_token or uuid.uuid4().hex
    owner_token = _owner_token or str(job["owner_token"])
    if job.get("owner_token") != owner_token:
        return _cache_copy(job.get("result") or {})
    job["runner_task"] = asyncio.current_task()
    job["status"] = "running"
    job["updated_ts"] = time.time()
    catalog = await get_item_base_catalog(q=q if q else "", limit=ITEM_BASE_CATALOG_LIMIT)
    if not _item_base_market_job_is_owner(key, job, owner_token):
        return _cache_copy(job.get("result") or {})
    if q and not catalog.get("bases"):
        catalog = {**catalog, "bases": [_manual_item_base_market_base(q)]}
    bases = catalog.get("bases") or [_manual_item_base_market_base(q)]
    previous_rows: list[dict[str, Any]] = []
    if not q:
        previous_payload = None
        previous_cached = ITEM_BASE_MARKET_CACHE.get(
            _item_base_market_cache_key(league, target, status, "", ITEM_BASE_MARKET_MAX_BASES, min_ilvl)
        )
        if previous_cached:
            previous_payload = _cache_copy(previous_cached.get("data") or {})
        if previous_payload and not _item_base_market_payload_is_error_only(previous_payload):
            previous_rows = list(previous_payload.get("rows") or [])
        if not previous_rows:
            latest = _read_item_base_market_history_snapshot(league=league, target=target, status=status) or read_latest_rates(
                league=league,
                category=ITEM_BASE_MARKET_CATEGORY,
                target=target,
                status=status,
            )
            latest_source = str((latest or {}).get("source") or "")
            if latest and _item_base_market_can_reuse_previous_source(latest_source):
                previous_rows = await _enrich_stored_item_base_market_rows(
                    latest.get("rows") or [],
                    min_ilvl=min_ilvl,
                    stored_source=latest_source,
                )
                if not _item_base_market_job_is_owner(key, job, owner_token):
                    return _cache_copy(job.get("result") or {})

    if previous_rows:
        previous_rows = _item_base_market_rows_matching_min_ilvl(previous_rows, min_ilvl)

    priority_recheck_count = 0
    normal_scan_count = 0
    scan_checkpoint: dict[str, Any] | None = None
    scan_fingerprint: str | None = None
    scan_bases: list[dict[str, Any]] = []
    scan_base_indices: dict[str, int] = {}
    pending_scan: list[dict[str, Any]] = []
    cooldowns: dict[str, float] = {}
    legacy_normal: list[str] = []
    scan_cursor = 0
    restored_partial_rows: list[dict[str, Any]] = []
    if q:
        selected_bases = bases[: min(limit, ITEM_BASE_MARKET_EXACT_BASE_LIMIT)]
        scan_cursor_key = None
        scan_start = None
        scan_next = None
    else:
        scan_cursor_key = _item_base_market_scan_cursor_key(league, target, status, min_ilvl)
        scan_bases = bases[:ITEM_BASE_MARKET_SCAN_LIMIT]
        scan_fingerprint = _item_base_market_scan_catalog_fingerprint(scan_bases)
        scan_checkpoint = _item_base_market_scan_checkpoint(
            scan_cursor_key,
            fingerprint=scan_fingerprint,
            base_count=len(scan_bases),
        )
        if scan_checkpoint:
            cooldowns = scan_checkpoint["cooldowns"]
            legacy_normal = scan_checkpoint["legacy_normal"]
            restored_partial_rows = list(scan_checkpoint["partial_rows"])
            if restored_partial_rows:
                previous_rows = _merge_item_base_market_scan_rows(previous_rows, restored_partial_rows)
        by_base_id = {str(base.get("id") or ""): base for base in scan_bases if base.get("id")}
        if scan_checkpoint and scan_checkpoint["pending"] and all(item["id"] in by_base_id for item in scan_checkpoint["pending"]):
            pending_scan = list(scan_checkpoint["pending"])
            selected_bases = [by_base_id[item["id"]] for item in pending_scan]
            scan_start = int(scan_checkpoint["cursor"])
            scan_cursor = scan_start
            scan_base_indices = {str(base.get("id") or ""): index for index, base in enumerate(scan_bases)}
            scan_next = scan_start
            priority_recheck_count = sum(1 for item in pending_scan if item["priority"])
            normal_scan_count = len(pending_scan) - priority_recheck_count
        else:
            scan_cursor = int((scan_checkpoint or {}).get("cursor", ITEM_BASE_MARKET_SCAN_CURSORS.get(scan_cursor_key, 0))) % max(1, len(scan_bases))
            ITEM_BASE_MARKET_SCAN_CURSORS[scan_cursor_key] = scan_cursor
            eligible = [base for base in scan_bases if base.get("id") not in cooldowns]
            priority_bases = _item_base_market_priority_bases(eligible, previous_rows, target=target)
            deprioritized_keys = _item_base_market_low_priority_base_keys(previous_rows, target=target)
            deprioritized_keys.update(cooldowns)
            if legacy_normal:
                visited = set(legacy_normal)
                if any(base.get("id") not in visited and not (_base_market_base_keys(base) & deprioritized_keys) for base in eligible):
                    deprioritized_keys.update(visited)
                legacy_normal = []
            selected_bases, scan_start, scan_next, priority_recheck_count, normal_scan_count = _item_base_market_scan_batch(
                scan_bases,
                scan_cursor_key,
                priority_bases=priority_bases,
                deprioritized_keys=deprioritized_keys,
            )
            scan_base_indices = {str(base.get("id") or ""): index for index, base in enumerate(scan_bases)}
            priority_ids = {str(base.get("id") or "") for base in priority_bases}
            pending_scan = [
                {"id": str(base.get("id") or ""), "priority": str(base.get("id") or "") in priority_ids}
                for base in selected_bases
                if base.get("id")
            ]
            scan_checkpoint = {"version": ITEM_BASE_MARKET_SCAN_CHECKPOINT_VERSION, "fingerprint": scan_fingerprint, "cursor": scan_cursor, "pending": pending_scan}
            _save_item_base_market_scan_checkpoint(
                scan_cursor_key,
                fingerprint=scan_fingerprint,
                cursor=scan_cursor,
                pending=pending_scan,
                partial_rows=restored_partial_rows,
                cooldowns=cooldowns,
            )
    errors = list(catalog.get("errors") or [])
    job["base_total"] = len(selected_bases)
    job["catalog_total"] = len(bases)
    job["scan_start"] = scan_start
    job["scan_next"] = scan_next
    job["priority_recheck_count"] = priority_recheck_count
    job["scan_batch_size"] = len(selected_bases)
    job["fast_scan_limit"] = _item_base_market_fast_scan_limit(scan_bases) if not q else None
    job["total"] = len(bases) if not q else None

    rates = {}
    if selected_bases:
        _, rates = await _currency_rates_for_target(league, target, status="any")
    if not _item_base_market_job_is_owner(key, job, owner_token):
        return _cache_copy(job.get("result") or {})
    recent_demand_by_id = {}
    if selected_bases:
        recent_demand_by_id = _item_base_market_recent_demand_map(
            league=league,
            target=target,
            status=status,
            item_ids={
                str(_base_market_row_from_base(base, min_ilvl=min_ilvl).get("id") or "")
                for base in selected_bases
            },
        )

    rows: list[dict[str, Any]] = []
    exact_query_ids: list[str] = []
    source = "trade2/search+fetch:exact" if q else "trade2/search+fetch:rough"

    def row_keys(row: dict[str, Any]) -> set[str]:
        return _base_market_keys(row)

    def publish_result(extra_rows: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        combined_rows = [*rows, *(extra_rows or [])]
        if q:
            result_rows = _sort_item_base_market_rows(combined_rows)
        else:
            current_keys = {key for row in combined_rows for key in row_keys(row)}
            retained_previous_rows = [row for row in previous_rows if not (row_keys(row) & current_keys)]
            combined_rows = [*combined_rows, *retained_previous_rows]
            result_rows = _merge_item_base_market_rows(catalog, combined_rows, min_ilvl=min_ilvl)
        result = _item_base_market_exact_result(
            league=league,
            target=target,
            status=status,
            q=q,
            limit=len(result_rows) or limit,
            min_ilvl=min_ilvl,
            catalog=catalog,
            rows=result_rows,
            errors=errors,
            cached=False,
            refresh_job=job,
            source=source,
            stored=not bool(q),
            recent_demand_by_id=recent_demand_by_id,
        )
        result["query_ids"] = exact_query_ids
        observed_ts = _to_float(result.get("created_ts"))
        if observed_ts is not None:
            fresh_ids = {str(row.get("id") or "") for row in rows}
            for result_row in result.get("rows") or []:
                if str(result_row.get("id") or "") in fresh_ids:
                    result_row["stored_created_ts"] = observed_ts
        if not _item_base_market_job_is_owner(key, job, owner_token):
            return _cache_copy(job.get("result") or result)
        job["result"] = result
        has_collected_rows = any(_item_base_market_row_has_evidence(row) for row in combined_rows)
        if (not q or has_collected_rows) and not _item_base_market_payload_is_error_only(result):
            cache_created_ts = time.time()
            ITEM_BASE_MARKET_CACHE[_item_base_market_cache_key(league, target, status, q, ITEM_BASE_MARKET_MAX_BASES, min_ilvl)] = {
                "created_ts": cache_created_ts,
                "data": result,
            }
            if q:
                ITEM_BASE_MARKET_CACHE[_item_base_market_exact_cache_key(league, target, status, q, min_ilvl)] = {
                    "created_ts": cache_created_ts,
                    "data": result,
                }
        return result

    def persist_priced_result(result: dict[str, Any]) -> None:
        if not _item_base_market_job_is_owner(key, job, owner_token):
            return
        priced_rows = [
            # `result.rows` намеренно сохраняет прежние строки из кэша/checkpoint
            # для UI. В новую запись истории входят только строки, полученные
            # этим запуском, иначе старые цены выглядят свежими после каждого скана.
            row
            for row in rows
            if _to_float(row.get("low")) is not None or _to_float(row.get("best")) is not None
        ]
        observed_ts = _to_float(result.get("created_ts"))
        if observed_ts is not None:
            priced_ids = {str(row.get("id") or "") for row in priced_rows}
            for row in priced_rows:
                row["stored_created_ts"] = observed_ts
            for result_row in result.get("rows") or []:
                if str(result_row.get("id") or "") in priced_ids:
                    result_row["stored_created_ts"] = observed_ts
        if priced_rows:
            log_market_history({**result, "rows": priced_rows}, history_path=HISTORY_PATH)
            if not q and scan_cursor_key is not None:
                save_scan_checkpoint(retry_at=_to_float(job.get("retry_at")))

    def save_scan_checkpoint(
        retry_at: float | None = None,
        partial_rows: list[dict[str, Any]] | None = None,
    ) -> None:
        if q or scan_cursor_key is None or scan_fingerprint is None:
            return
        if not _item_base_market_job_is_owner(key, job, owner_token):
            return
        job["scan_next"] = scan_cursor
        _advance_item_base_market_scan_cursor(scan_cursor_key, scan_cursor)
        checkpoint_partial_rows = (
            _merge_item_base_market_scan_rows(restored_partial_rows, rows) if partial_rows is None else partial_rows
        )
        if scan_checkpoint is not None:
            scan_checkpoint["cursor"] = scan_cursor
            scan_checkpoint["pending"] = list(pending_scan)
            scan_checkpoint["retry_at"] = retry_at
            scan_checkpoint["partial_rows"] = checkpoint_partial_rows
        _save_item_base_market_scan_checkpoint(
            scan_cursor_key,
            fingerprint=scan_fingerprint,
            cursor=scan_cursor,
            pending=pending_scan,
            retry_at=retry_at,
            partial_rows=checkpoint_partial_rows,
            cooldowns=cooldowns,
            legacy_normal=legacy_normal,
        )

    def finish_scan_attempt(base: dict[str, Any], retry_at: float | None = None) -> None:
        nonlocal scan_cursor
        if q or scan_cursor_key is None:
            return
        base_id = str(base.get("id") or "")
        descriptor_index = next((i for i, item in enumerate(pending_scan) if item["id"] == base_id), None)
        if descriptor_index is None:
            return
        descriptor = pending_scan.pop(descriptor_index)
        if not descriptor.get("deferred") and not descriptor["priority"] and base_id in scan_base_indices:
            scan_cursor = (scan_base_indices[base_id] + 1) % max(1, len(scan_bases))
        if retry_at is not None:
            if descriptor.get("deferred"):
                cooldowns[base_id] = retry_at + ITEM_BASE_MARKET_FAILURE_COOLDOWN
            else:
                # Одна повторная попытка в хвосте партии, без отката курсора.
                pending_scan.append({**descriptor, "deferred": True})
        save_scan_checkpoint(retry_at=retry_at)

    publish_result()
    base_index = 0
    attempts = 0
    job["attempted_base_ids"] = []
    job["completed_base_ids"] = []
    job["fetched_base_ids"] = []
    job["http_429_count"] = 0
    job["timeout_count"] = 0
    while base_index < len(selected_bases):
        if not _item_base_market_job_is_owner(key, job, owner_token):
            return _cache_copy(job.get("result") or {})
        base = selected_bases[base_index]
        base_id = str(base.get("id") or "")
        query_type = str(_base_market_row_from_base(base, min_ilvl=min_ilvl).get("query_type") or "").strip()
        if not query_type:
            rows.append(
                {
                    **_base_market_row_from_base(base, min_ilvl=min_ilvl),
                    **_base_market_stats([], 0),
                    "sample_lots": [],
                    "error": "base type is empty",
                    "total_scope": "exact",
                    "fetched_count": 0,
                }
            )
            base_index += 1
            job["processed_count"] = base_index
            finish_scan_attempt(base)
            job["updated_ts"] = time.time()
            publish_result()
            continue
        job["attempted_base_ids"].append(base_id)
        try:
            market_search = await _post_search(
                league,
                _item_base_market_query(query_type, status, min_ilvl=min_ilvl),
                api_base=ITEM_BASE_MARKET_TRADE2_BASE,
                rough=not q,
            )
            if not _item_base_market_job_is_owner(key, job, owner_token):
                return _cache_copy(job.get("result") or {})
            if market_search.get("id"):
                exact_query_ids.append(market_search["id"])
            row = await _fetch_item_base_market_row_from_search(
                base,
                market_search,
                target,
                rates,
                min_ilvl=min_ilvl,
                fetch_limit=bounded_sample_limit if q else ITEM_BASE_MARKET_ROUGH_SAMPLE_LIMIT,
                rough=not q,
            )
            if not _item_base_market_job_is_owner(key, job, owner_token):
                return _cache_copy(job.get("result") or {})
        except Exception as exc:
            if not _item_base_market_job_is_owner(key, job, owner_token):
                return _cache_copy(job.get("result") or {})
            error_text = str(exc) or type(exc).__name__
            waiting_before_search = isinstance(exc, Trade2RateLimitWaitError)
            if waiting_before_search:
                job["attempted_base_ids"].pop()
            row = {
                **_base_market_row_from_base(base, min_ilvl=min_ilvl),
                **_base_market_stats([], 0),
                "sample_lots": [],
                "error": error_text,
                "waiting_before_search": waiting_before_search,
                "http_429": isinstance(exc, ItemBaseHTTP429Error),
                "timed_out": isinstance(exc, (TimeoutError, httpx.TimeoutException)),
                "total_scope": "exact",
                "fetched_count": 0,
            }

        if row.get("timed_out"):
            job["timeout_count"] += 1
        if row.get("http_429"):
            job["http_429_count"] += 1
        if not row.get("error"):
            job["completed_base_ids"].append(base_id)
            if row.get("fetched_count"):
                job["fetched_base_ids"].append(base_id)
        retry_after = _retry_after_from_error(row.get("error"))
        if retry_after is not None:
            attempts += 1
            if q:
                rows.append(row)
            else:
                errors.append({"id": base_id, "error": row["error"]})
            base_index += 1
            job["attempts"] = attempts
            job["status"] = "rate_limited"
            job["retry_after"] = retry_after
            job["retry_at"] = time.time() + retry_after
            if row.get("waiting_before_search"):
                save_scan_checkpoint(retry_at=job["retry_at"])
            else:
                finish_scan_attempt(base, job["retry_at"])
            job["error"] = str(row.get("error"))
            job["processed_count"] = base_index
            if row.get("total") is not None:
                job["total"] = row.get("total")
            job["fetched_count"] = sum(int(item.get("fetched_count") or item.get("raw_count") or 0) for item in rows)
            job["clean_count"] = sum(int(item.get("clean_count") or item.get("count") or 0) for item in rows)
            job["updated_ts"] = time.time()
            result = publish_result()
            if not q:
                persist_priced_result(result)
            return _cache_copy(result)

        attempts = 0
        job["attempts"] = max(int(job.get("attempts") or 0), 1)
        base_index += 1
        job["processed_count"] = base_index
        if row.get("error") and not q:
            if base_id:
                cooldowns[base_id] = time.time() + ITEM_BASE_MARKET_FAILURE_COOLDOWN
            errors.append({"id": base_id, "error": row["error"]})
        else:
            rows.append(row)
        finish_scan_attempt(base)
        if q and row.get("total") is not None:
            job["total"] = row.get("total")
        job["fetched_count"] = sum(int(item.get("fetched_count") or item.get("raw_count") or 0) for item in rows)
        job["clean_count"] = sum(int(item.get("clean_count") or item.get("count") or 0) for item in rows)
        job["status"] = "running"
        job["error"] = None
        job["updated_ts"] = time.time()
        publish_result()
        if base_index < len(selected_bases):
            await asyncio.sleep(DEFAULT_RATE_LIMIT_DELAY)

    job["status"] = "done"
    job["updated_ts"] = time.time()
    job["error"] = None
    if not q:
        save_scan_checkpoint()
    result = publish_result()
    persist_priced_result(result)
    return _cache_copy(result)


def start_item_base_market_refresh_job(
    *,
    league: str,
    target: str,
    status: str,
    q: str,
    limit: int = ITEM_BASE_MARKET_MAX_BASES,
    min_ilvl: int | None = None,
    sample_limit: int | None = None,
) -> tuple[dict[str, Any], Any | None]:
    q = q.strip()
    limit = _bounded_item_base_market_limit(limit)
    collection_min_ilvl = _item_base_market_min_ilvl(min_ilvl)
    bounded_sample_limit = _bounded_item_base_sample_limit(sample_limit)
    key = _item_base_market_job_key(league, target, status, q, collection_min_ilvl, bounded_sample_limit)
    now = time.time()
    existing = ITEM_BASE_MARKET_JOBS.get(key)
    if existing and existing.get("status") in {"queued", "running"}:
        runner_task = existing.get("runner_task")
        if runner_task is not None and not runner_task.done():
            return existing, None
    if existing and now - float(existing.get("created_ts") or now) < ITEM_BASE_MARKET_JOB_TTL:
        if existing.get("status") in {"queued", "running"}:
            if not _item_base_market_job_is_stale(existing, now):
                return existing, None
        if existing.get("status") == "rate_limited":
            retry_at = _to_float(existing.get("retry_at")) or 0.0
            if retry_at > now:
                return existing, None
    if not q:
        durable_retry_at = _item_base_market_scan_retry_at(
            _item_base_market_scan_cursor_key(league, target, status, collection_min_ilvl)
        )
        if durable_retry_at and durable_retry_at > now:
            waiting_job = {
                "id": "|".join(str(part) for part in key),
                "status": "rate_limited",
                "created_ts": now,
                "updated_ts": now,
                "retry_at": durable_retry_at,
                "retry_after": max(1, int(durable_retry_at - now)),
                "attempts": 0,
                "sample_limit": bounded_sample_limit,
                "total": None,
                "base_total": 0,
                "processed_count": 0,
                "fetched_count": 0,
                "clean_count": 0,
                "priority_recheck_count": 0,
                "error": None,
            }
            ITEM_BASE_MARKET_JOBS[key] = waiting_job
            return waiting_job, None
    owner_token = uuid.uuid4().hex
    job = {
        "id": "|".join(str(part) for part in key),
        "status": "queued",
        "created_ts": now,
        "updated_ts": now,
        "attempts": 0,
        "sample_limit": bounded_sample_limit,
        "total": None,
        "base_total": 0,
        "processed_count": 0,
        "fetched_count": 0,
        "clean_count": 0,
        "priority_recheck_count": 0,
        "error": None,
        "owner_token": owner_token,
    }
    ITEM_BASE_MARKET_JOBS[key] = job
    coroutine = run_item_base_market_refresh_job(
        league=league,
        target=target,
        status=status,
        q=q,
        limit=limit,
        min_ilvl=collection_min_ilvl,
        sample_limit=bounded_sample_limit,
        _owner_token=owner_token,
    )
    return job, coroutine


async def get_item_base_market(
    league: str,
    target: str = "exalted",
    status: str = "any",
    q: str = "",
    limit: int = 0,
    min_ilvl: int | None = None,
    force_refresh: bool = False,
    sample_limit: int | None = None,
    price_trigger: str = "",
    price_value: float | None = None,
    price_currency: str = "",
    hide_weak_activity: bool = False,
) -> dict[str, Any]:
    q = q.strip()
    limit = _bounded_item_base_market_limit(limit)
    display_min_ilvl = _item_base_market_min_ilvl(min_ilvl)
    collection_min_ilvl = display_min_ilvl
    bounded_sample_limit = _bounded_item_base_sample_limit(sample_limit)
    price_filter = await _item_base_market_price_filter(
        league=league,
        target=target,
        price_trigger=price_trigger,
        price_value=price_value,
        price_currency=price_currency,
    )
    cache_key = _item_base_market_cache_key(league, target, status, q, limit, collection_min_ilvl)
    canonical_cache_key = _item_base_market_cache_key(league, target, status, "", ITEM_BASE_MARKET_MAX_BASES, collection_min_ilvl)
    exact_cache_key = _item_base_market_exact_cache_key(league, target, status, q, collection_min_ilvl)
    min_visible_lots = _item_base_market_min_visible_lots(q)
    active_refresh_job: dict[str, Any] | None = None
    active_refresh_payload: dict[str, Any] | None = None
    if not force_refresh:
        cached = ITEM_BASE_MARKET_CACHE.get(cache_key)
        if not cached and q:
            cached = ITEM_BASE_MARKET_CACHE.get(exact_cache_key)
        if cached and time.time() - cached["created_ts"] < ITEM_BASE_MARKET_CACHE_TTL:
            payload = _cache_copy(cached["data"])
            if not _item_base_market_payload_is_error_only(payload) and not _item_base_market_payload_is_incomplete_background_result(payload, q):
                rows = _filter_item_base_market_rows(payload.get("rows") or [], q)
                rows = _item_base_market_rows_matching_min_ilvl(rows, display_min_ilvl)
                rows = _visible_item_base_market_rows(rows, min_lots=min_visible_lots, hide_weak_activity=hide_weak_activity)
                _apply_item_base_market_price_filter(payload, rows, limit=limit, price_filter=price_filter)
                payload["cached"] = True
                return payload
        job = ITEM_BASE_MARKET_JOBS.get(_item_base_market_job_key(league, target, status, q, collection_min_ilvl, bounded_sample_limit))
        if job and time.time() - float(job.get("created_ts") or 0) < ITEM_BASE_MARKET_JOB_TTL:
            active_refresh_job = _item_base_market_job_view(job)
            job_status = str(job.get("status") or "")
            result = _cache_copy(job.get("result") or {})
            if result:
                rows = _filter_item_base_market_rows(result.get("rows") or [], q)
                rows = _item_base_market_rows_matching_min_ilvl(rows, display_min_ilvl)
                rows = _visible_item_base_market_rows(rows, min_lots=min_visible_lots, hide_weak_activity=hide_weak_activity)
                _apply_item_base_market_price_filter(result, rows, limit=limit, price_filter=price_filter)
                result["refresh_job"] = active_refresh_job
                result["cached"] = False
                active_refresh_payload = result
                if job_status not in ITEM_BASE_MARKET_INCOMPLETE_JOB_STATUSES or (q and result.get("rows")):
                    return result
            try:
                catalog = await get_item_base_catalog(q=q, limit=ITEM_BASE_CATALOG_LIMIT)
                if q and not catalog.get("bases"):
                    catalog = {**catalog, "bases": [_manual_item_base_market_base(q)]}
            except Exception:
                catalog = {"bases": [_manual_item_base_market_base(q)], "source": "manual", "total": 1}
            pending = _item_base_market_pending_result(
                league=league,
                target=target,
                status=status,
                q=q,
                limit=limit,
                min_ilvl=collection_min_ilvl,
                job=job,
                catalog=catalog,
            )
            rows = _visible_item_base_market_rows(
                pending.get("rows") or [],
                min_lots=min_visible_lots,
                hide_weak_activity=hide_weak_activity,
            )
            pending = _apply_item_base_market_price_filter(pending, rows, limit=limit, price_filter=price_filter)
            active_refresh_payload = pending
            if job_status not in ITEM_BASE_MARKET_INCOMPLETE_JOB_STATUSES or (q and pending.get("rows")):
                return pending
        cached = None
        if cache_key != canonical_cache_key:
            cached = ITEM_BASE_MARKET_CACHE.get(canonical_cache_key)
        if cached and time.time() - cached["created_ts"] < ITEM_BASE_MARKET_CACHE_TTL:
            payload = _cache_copy(cached["data"])
            if not _item_base_market_payload_is_error_only(payload) and not _item_base_market_payload_is_incomplete_background_result(payload, q):
                rows = _filter_item_base_market_rows(payload.get("rows") or [], q)
                rows = _item_base_market_rows_matching_min_ilvl(rows, display_min_ilvl)
                rows = _visible_item_base_market_rows(rows, min_lots=min_visible_lots, hide_weak_activity=hide_weak_activity)
                _apply_item_base_market_price_filter(payload, rows, limit=limit, price_filter=price_filter)
                payload["cached"] = True
                if active_refresh_job is not None:
                    payload["refresh_job"] = active_refresh_job
                return payload
        latest = _read_item_base_market_history_snapshot(league=league, target=target, status=status) or read_latest_rates(
            league=league,
            category=ITEM_BASE_MARKET_CATEGORY,
            target=target,
            status=status,
        )
        latest_source = str((latest or {}).get("source") or "")
        if latest and "exact" in latest_source:
            latest = None
        if latest:
            catalog = await get_item_base_catalog(q="", limit=ITEM_BASE_CATALOG_LIMIT)
            enriched_latest_rows = await _enrich_stored_item_base_market_rows(
                latest.get("rows") or [],
                min_ilvl=collection_min_ilvl,
                stored_source=latest_source,
            )
            rows = _merge_item_base_market_rows(catalog, enriched_latest_rows, min_ilvl=collection_min_ilvl)
            rows = _filter_item_base_market_rows(rows, q)
            rows = _item_base_market_rows_matching_min_ilvl(rows, display_min_ilvl)
            rows = _visible_item_base_market_rows(rows, min_lots=min_visible_lots, hide_weak_activity=hide_weak_activity)
            payload = {
                **latest,
                "schema_version": "poe2-item-base-market/v1",
                "category": ITEM_BASE_MARKET_CATEGORY,
                "catalog_total": catalog.get("total") or len(rows),
                "basis": "stored clean normal bases, price chart uses low market",
                "cached": True,
                "stored": True,
            }
            payload = _apply_item_base_market_price_filter(payload, rows, limit=limit, price_filter=price_filter)
            if active_refresh_job is not None:
                payload["refresh_job"] = active_refresh_job
            return payload
        if active_refresh_payload is not None and active_refresh_payload.get("rows"):
            return active_refresh_payload
        catalog = await get_item_base_catalog(q=q, limit=ITEM_BASE_CATALOG_LIMIT)
        if q and not catalog.get("bases"):
            catalog = {**catalog, "bases": [_manual_item_base_market_base(q)], "total": 1, "matched_total": 1}
        rows = _sort_item_base_market_rows(_base_market_catalog_rows(catalog, min_ilvl=collection_min_ilvl))
        payload = _item_base_market_exact_result(
            league=league,
            target=target,
            status=status,
            q=q,
            limit=limit,
            min_ilvl=collection_min_ilvl,
            catalog=catalog,
            rows=rows,
            errors=list(catalog.get("errors") or []),
            cached=False,
            source="item-base-catalog",
            stored=True,
        )
        visible_rows = _visible_item_base_market_rows(rows, min_lots=min_visible_lots, hide_weak_activity=hide_weak_activity)
        payload = _apply_item_base_market_price_filter(payload, visible_rows, limit=limit, price_filter=price_filter)
        if active_refresh_job is not None:
            payload["refresh_job"] = active_refresh_job
        return payload

    job, coroutine = start_item_base_market_refresh_job(
        league=league,
        target=target,
        status=status,
        q=q,
        limit=ITEM_BASE_MARKET_SCAN_LIMIT if not q else limit,
        min_ilvl=collection_min_ilvl,
        sample_limit=bounded_sample_limit,
    )
    if coroutine is None:
        result = _cache_copy(job.get("result") or {})
        if not result:
            catalog = await get_item_base_catalog(q=q, limit=ITEM_BASE_CATALOG_LIMIT)
            if q and not catalog.get("bases"):
                catalog = {**catalog, "bases": [_manual_item_base_market_base(q)], "total": 1, "matched_total": 1}
            result = _item_base_market_pending_result(
                league=league,
                target=target,
                status=status,
                q=q,
                limit=limit,
                min_ilvl=collection_min_ilvl,
                job=job,
                catalog=catalog,
            )
    else:
        result = await coroutine
    rows = _filter_item_base_market_rows(result.get("rows") or [], q)
    rows = _item_base_market_rows_matching_min_ilvl(rows, display_min_ilvl)
    rows = _visible_item_base_market_rows(rows, min_lots=min_visible_lots, hide_weak_activity=hide_weak_activity)
    _apply_item_base_market_price_filter(result, rows, limit=limit, price_filter=price_filter)
    result["refresh_job"] = _item_base_market_job_view(job)
    return _cache_copy(result)


def _filter_item_base_market_rows(rows: list[dict[str, Any]], q: str) -> list[dict[str, Any]]:
    q = q.strip().lower()
    if not q:
        return list(rows)
    return [
        row
        for row in rows
        if q in " ".join(
            str(row.get(key) or "")
            for key in (
                "text",
                "text_ru",
                "query_type",
                "category",
                "category_label",
                "category_label_ru",
                "base_class",
                "base_class_label",
                "base_class_label_ru",
            )
        ).lower()
    ]


def _seller_lots_query(seller: str, text: str, status: str, text_field: str = "type") -> dict[str, Any]:
    query: dict[str, Any] = {
        "status": {"option": status},
        "stats": [{"type": "and", "filters": []}],
        "filters": _priced_trade_filters({"account": {"input": seller}}),
    }
    if text:
        if text_field not in {"type", "term"}:
            raise ValueError("text_field must be 'type' or 'term'")
        query[text_field] = text
    return query


def _rarity_option(rarity: str | None) -> str | None:
    if not rarity:
        return None
    value = rarity.lower()
    return value if value in {"normal", "magic", "rare", "unique"} else None


def _stat_filter(
    stat_id: str,
    weight: float | None = None,
    value_range: dict[str, float | None] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {"id": stat_id, "disabled": False}
    value: dict[str, Any] = {}
    if weight is not None:
        value["weight"] = weight
    if value_range:
        if value_range.get("min") is not None:
            value["min"] = value_range["min"]
        if value_range.get("max") is not None:
            value["max"] = value_range["max"]
    if value:
        payload["value"] = value
    return payload


def _stat_mod_priority(mod: dict[str, Any]) -> int:
    kind = mod.get("type") or ""
    text = _clean_trade_text(mod.get("text") or mod.get("name") or "")
    score = {
        "pseudo": 95,
        "explicit": 70,
        "fractured": 75,
        "implicit": 45,
        "rune": 40,
        "desecrated": 40,
    }.get(kind, 20)
    if IMPORTANT_STAT_RE.search(text):
        score += 30
    tier = str(mod.get("tier") or "")
    tier_match = re.search(r"(\d+)", tier)
    if tier_match:
        tier_num = int(tier_match.group(1))
        if tier_num <= 2:
            score += 15
        elif tier_num >= 7:
            score -= 10
    return score


def _normalize_profile_stat_ids(values: Any) -> tuple[str, ...]:
    if values in (None, ""):
        return ()
    if isinstance(values, str):
        raw_values = re.split(r"[\s,]+", values)
    elif isinstance(values, (list, tuple, set)):
        raw_values = []
        for value in values:
            raw_values.extend(re.split(r"[\s,]+", str(value or "")))
    else:
        raw_values = [str(values)]

    result: list[str] = []
    seen: set[str] = set()
    for value in raw_values:
        stat_id = str(value or "").strip()
        if not stat_id or stat_id in seen or len(stat_id) > 140:
            continue
        if not re.match(r"^[A-Za-z0-9_.:-]+$", stat_id):
            continue
        seen.add(stat_id)
        result.append(stat_id)
        if len(result) >= SELLER_MARKET_PROFILE_MAX_STATS:
            break
    return tuple(result)


def _normalize_stat_value_ranges(values: Any) -> dict[str, dict[str, float | None]]:
    if values in (None, ""):
        return {}
    if isinstance(values, str):
        try:
            values = json.loads(values)
        except json.JSONDecodeError:
            return {}
    if not isinstance(values, dict):
        return {}

    result: dict[str, dict[str, float | None]] = {}
    for raw_stat_id, raw_range in values.items():
        stat_ids = _normalize_profile_stat_ids([raw_stat_id])
        if not stat_ids or not isinstance(raw_range, dict):
            continue
        min_value = _to_float(raw_range.get("min"))
        max_value = _to_float(raw_range.get("max"))
        if min_value is None and max_value is None:
            continue
        if min_value is not None and max_value is not None and min_value > max_value:
            min_value, max_value = max_value, min_value
        result[stat_ids[0]] = {"min": min_value, "max": max_value}
    return result


def _manual_stat_profile(
    preferred_stat_ids: Any = None,
    ignored_stat_ids: Any = None,
    base_mode: Any = None,
    tier_stat_ids: Any = None,
    stat_value_ranges: Any = None,
    base_only: Any = None,
) -> dict[str, Any]:
    tier_stats = _normalize_profile_stat_ids(tier_stat_ids)
    ranges = _normalize_stat_value_ranges(stat_value_ranges)
    preferred = _normalize_profile_stat_ids(preferred_stat_ids)
    preferred_set = set(preferred)
    for stat_id in [*tier_stats, *ranges.keys()]:
        if stat_id not in preferred_set:
            preferred_set.add(stat_id)
            preferred = (*preferred, stat_id)
    ignored = tuple(
        stat_id
        for stat_id in _normalize_profile_stat_ids(ignored_stat_ids)
        if stat_id not in preferred_set
    )
    normalized_base_mode = str(base_mode or "default").strip().lower()
    if normalized_base_mode not in {"default", "required", "ignored"}:
        normalized_base_mode = "default"
    normalized_base_only = str(base_only or "").strip().lower() in {"1", "true", "yes", "on"}
    return {
        "preferred_stat_ids": preferred,
        "ignored_stat_ids": ignored,
        "base_mode": normalized_base_mode,
        "tier_stat_ids": tier_stats,
        "stat_value_ranges": ranges,
        "base_only": normalized_base_only,
    }


def _profile_has_rules(profile: dict[str, Any] | None) -> bool:
    if not profile:
        return False
    return bool(
        profile.get("preferred_stat_ids")
        or profile.get("ignored_stat_ids")
        or profile.get("base_mode") in {"required", "ignored"}
        or profile.get("tier_stat_ids")
        or profile.get("stat_value_ranges")
        or profile.get("base_only")
    )


def _profile_requires_base(profile: dict[str, Any] | None) -> bool:
    if (profile or {}).get("base_only"):
        return True
    return (profile or {}).get("base_mode") != "ignored"


def _extract_mod_text(raw_mod: Any) -> str:
    if isinstance(raw_mod, dict):
        return _clean_trade_text(
            raw_mod.get("description")
            or raw_mod.get("text")
            or raw_mod.get("name")
            or ""
        )
    return _clean_trade_text(raw_mod)


def _extract_mod_lines(raw_mods: Any) -> list[str]:
    if not isinstance(raw_mods, list):
        return []
    return [text for text in (_extract_mod_text(mod) for mod in raw_mods) if text]


def _normalize_trade_stat_hash(value: Any) -> str:
    stat_id = str(value or "").strip()
    if stat_id.startswith("stat."):
        return stat_id[5:]
    return stat_id


def _first_number_in_text(text: str) -> float | None:
    match = re.search(r"[+-]?\d+(?:[.,]\d+)?", text or "")
    if not match:
        return None
    return _to_float(match.group(0).replace(",", "."))


def _item_stat_mods(item: dict[str, Any]) -> list[dict[str, Any]]:
    extended = item.get("extended") or {}
    extended_mods = extended.get("mods") or {}
    extended_hashes = extended.get("hashes") or {}
    raw_by_kind = {
        "implicit": item.get("implicitMods") or [],
        "explicit": item.get("explicitMods") or [],
        "fractured": item.get("fracturedMods") or [],
        "rune": item.get("runeMods") or [],
        "desecrated": item.get("desecratedMods") or [],
    }
    lines_by_kind = {kind: _extract_mod_lines(raw_list) for kind, raw_list in raw_by_kind.items()}

    result: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    # 1. Newer PoE2 trade2 format: *Mods entries are structured dicts with description/hash/mods.
    for kind, raw_list in raw_by_kind.items():
        if not isinstance(raw_list, list):
            continue
        for raw_entry in raw_list:
            if not isinstance(raw_entry, dict):
                continue
            stat_id = _normalize_trade_stat_hash(raw_entry.get("hash"))
            domain = str(raw_entry.get("domain") or kind).strip().lower() or kind
            if not stat_id or (domain, stat_id) in seen:
                continue
            seen.add((domain, stat_id))
            text = _extract_mod_text(raw_entry)
            sub_mods = [m for m in (raw_entry.get("mods") or []) if isinstance(m, dict)]
            first_sub = sub_mods[0] if sub_mods else {}
            magnitudes = [m for m in (first_sub.get("magnitudes") or []) if isinstance(m, dict)]
            first_mag = magnitudes[0] if magnitudes else {}
            min_val = _to_float(first_mag.get("min"))
            max_val = _to_float(first_mag.get("max"))
            if min_val is None and max_val is None:
                parsed_num = _first_number_in_text(text)
                if parsed_num is not None:
                    min_val = parsed_num
                    max_val = parsed_num
            result.append(
                {
                    "id": stat_id,
                    "type": domain,
                    "text": text,
                    "name": _clean_trade_text(first_sub.get("name") or ""),
                    "tier": first_sub.get("tier"),
                    "level": first_sub.get("level"),
                    "min": min_val,
                    "max": max_val,
                }
            )

    # 2. Legacy PoE2/PoE1 format: extended.mods paired with visible string lines.
    for kind, raw_mods in extended_mods.items():
        if not isinstance(raw_mods, list):
            continue
        visible_lines = lines_by_kind.get(kind) or []
        for index, raw_mod in enumerate(raw_mods):
            if not isinstance(raw_mod, dict):
                continue
            line = visible_lines[index] if index < len(visible_lines) else ""
            for magnitude in raw_mod.get("magnitudes") or []:
                stat_id = _normalize_trade_stat_hash(magnitude.get("hash") if isinstance(magnitude, dict) else None)
                if not stat_id or (kind, stat_id) in seen:
                    continue
                seen.add((kind, stat_id))
                result.append(
                    {
                        "id": stat_id,
                        "type": kind,
                        "text": line,
                        "name": _clean_trade_text(raw_mod.get("name") or ""),
                        "tier": raw_mod.get("tier"),
                        "level": raw_mod.get("level"),
                        "min": _to_float(magnitude.get("min")),
                        "max": _to_float(magnitude.get("max")),
                    }
                )

    # 3. Fallback via extended.hashes, resolving visible text via index if present.
    for kind, hash_entries in extended_hashes.items():
        if not isinstance(hash_entries, list):
            continue
        visible_lines = lines_by_kind.get(kind) or []
        for entry in hash_entries:
            stat_id = _normalize_trade_stat_hash(entry[0] if isinstance(entry, list) and entry else None)
            if not stat_id or (kind, stat_id) in seen:
                continue
            seen.add((kind, stat_id))
            line = ""
            if isinstance(entry, list) and len(entry) > 1 and isinstance(entry[1], list) and entry[1]:
                first_idx = _to_int(entry[1][0])
                if first_idx is not None and 0 <= first_idx < len(visible_lines):
                    line = visible_lines[first_idx]
            parsed_num = _first_number_in_text(line) if line else None
            result.append(
                {
                    "id": stat_id,
                    "type": kind,
                    "text": line,
                    "name": "",
                    "tier": None,
                    "level": None,
                    "min": parsed_num,
                    "max": parsed_num,
                }
            )
    return result


def _lot_key_stat_mods(
    lot: dict[str, Any],
    max_count: int = SELLER_MARKET_MAX_STAT_FILTERS,
    profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    if (profile or {}).get("base_only"):
        return []
    preferred = set((profile or {}).get("preferred_stat_ids") or ())
    ignored = set((profile or {}).get("ignored_stat_ids") or ())
    for mod in lot.get("stat_mods") or []:
        stat_id = mod.get("id")
        kind = mod.get("type")
        if not stat_id or stat_id in seen or kind not in COMPARABLE_STAT_TYPES:
            continue
        if preferred and stat_id not in preferred:
            continue
        if not preferred and stat_id in ignored:
            continue
        seen.add(stat_id)
        candidates.append(mod)

    if preferred:
        preferred_order = {stat_id: index for index, stat_id in enumerate((profile or {}).get("preferred_stat_ids") or ())}
        candidates.sort(key=lambda mod: (preferred_order.get(mod.get("id"), 10_000), -_stat_mod_priority(mod)))
    else:
        candidates.sort(key=_stat_mod_priority, reverse=True)
    return candidates[:max_count]


def _similar_lot_stat_group(
    lot: dict[str, Any],
    looseness: int,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    mods = _lot_key_stat_mods(lot, profile=profile)
    if not mods:
        return {"type": "and", "filters": []}

    ranges = (profile or {}).get("stat_value_ranges") or {}
    filters = [_stat_filter(mod["id"], value_range=ranges.get(mod["id"])) for mod in mods]
    if looseness == 0 or len(filters) == 1:
        return {"type": "and", "filters": filters}
    if looseness == 1:
        return {"type": "count", "value": {"min": max(1, len(filters) - 1)}, "filters": filters}

    return {"type": "count", "value": {"min": max(1, min(2, len(filters)))}, "filters": filters}


def _similar_lots_query(
    lot: dict[str, Any],
    status: str,
    looseness: int = 0,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    type_filters: dict[str, Any] = {}
    rarity = _rarity_option(lot.get("rarity"))
    if rarity and looseness < 2:
        type_filters["rarity"] = {"option": rarity}

    item_level = lot.get("item_level")
    if rarity not in {"unique"} and isinstance(item_level, int) and item_level > 0:
        tolerance = 5 if looseness == 0 else 10 if looseness == 1 else 15
        type_filters["ilvl"] = {"min": max(1, item_level - tolerance), "max": item_level + tolerance}

    filters = _priced_trade_filters()
    if type_filters:
        filters["type_filters"] = {"filters": type_filters}

    query: dict[str, Any] = {
        "status": {"option": status},
        "stats": [_similar_lot_stat_group(lot, looseness, profile)],
        "filters": filters,
    }
    if rarity == "unique" and lot.get("name"):
        query["term"] = lot["name"]
    elif _profile_requires_base(profile):
        query["type"] = lot.get("base_type") or lot.get("type_line") or lot.get("display_name")
    return query


def _to_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _to_int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _item_display_name(item: dict[str, Any]) -> str:
    name = _clean_trade_text(item.get("name") or "")
    type_line = _clean_trade_text(item.get("typeLine") or "")
    if name and type_line:
        return f"{name} {type_line}"
    return name or type_line or _clean_trade_text(item.get("baseType") or "") or "-"


def _listing_text_blob(lot: dict[str, Any]) -> str:
    return " ".join(
        str(part)
        for part in [
            lot.get("display_name"),
            lot.get("name"),
            lot.get("type_line"),
            lot.get("base_type"),
            lot.get("rarity"),
            " ".join(_extract_mod_lines(lot.get("explicit_mods"))),
        ]
        if part
    ).lower()


def _clean_trade_text(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("description") or value.get("text") or value.get("name") or ""
    text = str(value or "")
    if not text:
        return ""
    tags: set[str] = set()

    def _collect_tag(match: re.Match[str]) -> str:
        tags.add(match.group(1).upper())
        return ""

    text = re.sub(r"<<set:([A-Za-z0-9_]+)>>", _collect_tag, text)

    def _resolve_branch(match: re.Match[str]) -> str:
        branches: list[tuple[str, str]] = [(match.group(1).upper(), match.group(2))]
        for elif_match in re.finditer(r"<elif:([A-Za-z0-9_]+)>\{([^}]*)\}", match.group(3) or ""):
            branches.append((elif_match.group(1).upper(), elif_match.group(2)))
        for tag, branch_text in branches:
            if tag in tags:
                return branch_text
        return branches[0][1] if branches else ""

    text = re.sub(
        r"<if:([A-Za-z0-9_]+)>\{([^}]*)\}((?:<elif:[A-Za-z0-9_]+>\{[^}]*\})*)",
        _resolve_branch,
        text,
    )
    text = re.sub(r"\[[^\]|]*\|([^\]]+)\]", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _normalize_affix_text(value: Any) -> str:
    text = _clean_trade_text(value).lower()
    text = re.sub(r"[+-]?\d+(?:[.,]\d+)?", "#", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .;:,")


def _lot_affix_keys(
    lot: dict[str, Any],
    profile: dict[str, Any] | None = None,
) -> tuple[str, ...]:
    if (profile or {}).get("base_only"):
        return ()
    preferred = set((profile or {}).get("preferred_stat_ids") or ())
    ignored = set((profile or {}).get("ignored_stat_ids") or ())
    stat_ids = {
        f"stat:{mod.get('id')}"
        for mod in lot.get("stat_mods") or []
        if mod.get("id") and mod.get("type") in COMPARABLE_STAT_TYPES
        and (not preferred or mod.get("id") in preferred)
        and (preferred or mod.get("id") not in ignored)
    }
    if stat_ids:
        return tuple(sorted(stat_ids))
    if _profile_has_rules(profile):
        return ()
    return _lot_text_affix_keys(lot)


def _lot_text_affix_keys(lot: dict[str, Any]) -> tuple[str, ...]:
    keys = {
        key
        for mod in (lot.get("explicit_mods") or [])
        for key in [_normalize_affix_text(mod)]
        if key
    }
    return tuple(sorted(keys))


def _lot_base_key(lot: dict[str, Any]) -> str:
    return _clean_trade_text(lot.get("base_type") or lot.get("type_line") or lot.get("display_name")).lower()


def _item_level_matches(source: Any, candidate: Any, tolerance: int) -> bool:
    if not isinstance(source, int) or source <= 0:
        return True
    if not isinstance(candidate, int) or candidate <= 0:
        return True
    return abs(source - candidate) <= tolerance


def _official_stat_ids_from_keys(keys: set[str]) -> set[str]:
    return {key[5:] for key in keys if key.startswith("stat:")}


def _similarity_threshold(looseness: int, profile: dict[str, Any] | None = None) -> float:
    if (profile or {}).get("base_only"):
        return 45.0
    if looseness == 0:
        return 70.0
    if looseness == 1:
        return 55.0
    return 40.0


def _lot_similarity_details(
    target: dict[str, Any],
    candidate: dict[str, Any],
    looseness: int,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    target_affixes = set(_lot_affix_keys(target, profile))
    target_official = _official_stat_ids_from_keys(target_affixes)
    candidate_affixes = set(_lot_affix_keys(candidate, profile) if target_official else _lot_text_affix_keys(candidate))
    candidate_official = _official_stat_ids_from_keys(candidate_affixes)
    matched_stat_ids = sorted(target_official & candidate_official)
    matched_affixes = sorted(target_affixes & candidate_affixes)
    target_base = _lot_base_key(target)
    candidate_base = _lot_base_key(candidate)
    base_required = _profile_requires_base(profile)
    base_match = bool(target_base and candidate_base and target_base == candidate_base)
    target_level = target.get("item_level")
    candidate_level = candidate.get("item_level")
    level_tolerance = 5 if looseness == 0 else 10 if looseness == 1 else 15
    level_match = _item_level_matches(target_level, candidate_level, level_tolerance)

    score = 0.0
    if base_required and base_match:
        score += 45.0 if (profile or {}).get("base_only") else 25.0
    elif not base_required:
        score += 10.0
    if _rarity_option(target.get("rarity")) and _rarity_option(target.get("rarity")) == _rarity_option(candidate.get("rarity")):
        score += 15.0
    if level_match:
        score += 15.0
    if target_official:
        official_ratio = len(matched_stat_ids) / len(target_official)
        score += 45.0 * official_ratio
        if len(target_official) >= 2 and len(matched_stat_ids) >= 2:
            score += 10.0
        preferred = set((profile or {}).get("preferred_stat_ids") or ())
        if preferred and preferred <= candidate_official:
            score += 10.0
    elif target_affixes:
        score += 35.0 * (len(matched_affixes) / len(target_affixes))

    return {
        "score": round(min(100.0, score), 2),
        "base_match": base_match,
        "level_match": level_match,
        "level_tolerance": level_tolerance,
        "matched_affixes": matched_affixes,
        "matched_stat_ids": matched_stat_ids,
        "missing_stat_ids": sorted(target_official - candidate_official),
        "official_stat_overlap": len(matched_stat_ids),
        "official_stat_total": len(target_official),
    }


def _comparable_lot_profile(
    lot: dict[str, Any],
    looseness: int,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    affixes = _lot_affix_keys(lot, profile)
    if (profile or {}).get("base_only"):
        mode = "base-only"
        required_affixes = 0
        level_tolerance = 5 if looseness == 0 else 10 if looseness == 1 else 15
    elif looseness == 0:
        mode = "type-level-stat-ids"
        required_affixes = len(affixes)
        level_tolerance = 5
    elif looseness == 1:
        mode = "type-level-stat-ids-minus-one"
        required_affixes = max(0, len(affixes) - 1)
        level_tolerance = 10
    else:
        mode = "type-level-loose-stats"
        required_affixes = max(0, min(len(affixes), 2))
        level_tolerance = 15
    key_stats = _lot_key_stat_mods(lot, profile=profile)
    result = {
        "mode": mode,
        "base_mode": (profile or {}).get("base_mode") or "default",
        "base_type": lot.get("base_type") or lot.get("type_line") or lot.get("display_name"),
        "rarity": lot.get("rarity") or "",
        "item_level": lot.get("item_level"),
        "level_tolerance": level_tolerance,
        "affixes": list(affixes),
        "required_affixes": required_affixes,
        "stat_ids": [mod["id"] for mod in key_stats],
        "official_stat_count": len([mod for mod in key_stats if mod.get("id")]),
        "similarity_threshold": _similarity_threshold(looseness, profile),
    }
    if _profile_has_rules(profile):
        result["manual_profile"] = True
        result["preferred_stat_ids"] = list((profile or {}).get("preferred_stat_ids") or ())
        result["ignored_stat_ids"] = list((profile or {}).get("ignored_stat_ids") or ())
        result["tier_stat_ids"] = list((profile or {}).get("tier_stat_ids") or ())
        result["stat_value_ranges"] = dict((profile or {}).get("stat_value_ranges") or {})
        result["base_only"] = bool((profile or {}).get("base_only"))
    return result


def _stat_mod_by_id(lot: dict[str, Any], stat_id: str) -> dict[str, Any] | None:
    return next((mod for mod in lot.get("stat_mods") or [] if mod.get("id") == stat_id), None)


def _stat_mod_value(mod: dict[str, Any] | None) -> float | None:
    if not mod:
        return None
    max_value = _to_float(mod.get("max"))
    min_value = _to_float(mod.get("min"))
    return max_value if max_value is not None else min_value


def _stat_value_in_range(mod: dict[str, Any] | None, value_range: dict[str, float | None]) -> bool:
    value = _stat_mod_value(mod)
    if value is None:
        return False
    min_value = value_range.get("min")
    max_value = value_range.get("max")
    if min_value is not None and value < min_value:
        return False
    if max_value is not None and value > max_value:
        return False
    return True


def _stat_same_tier(target_mod: dict[str, Any] | None, candidate_mod: dict[str, Any] | None) -> bool:
    if not target_mod:
        return True
    target_tier = str(target_mod.get("tier") or "").strip().lower()
    target_level = _to_int(target_mod.get("level"))
    if not target_tier and target_level is None:
        return True
    if not candidate_mod:
        return False
    candidate_tier = str(candidate_mod.get("tier") or "").strip().lower()
    candidate_level = _to_int(candidate_mod.get("level"))
    if target_tier:
        return bool(candidate_tier) and candidate_tier == target_tier
    return candidate_level is not None and candidate_level == target_level


def _lot_matches_profile_constraints(
    target: dict[str, Any],
    candidate: dict[str, Any],
    profile: dict[str, Any] | None,
) -> bool:
    if not profile:
        return True
    for stat_id in profile.get("tier_stat_ids") or ():
        if not _stat_same_tier(_stat_mod_by_id(target, stat_id), _stat_mod_by_id(candidate, stat_id)):
            return False
    for stat_id, value_range in (profile.get("stat_value_ranges") or {}).items():
        if not _stat_value_in_range(_stat_mod_by_id(candidate, stat_id), value_range):
            return False
    return True


def _filter_comparable_lots(
    target: dict[str, Any],
    lots: list[dict[str, Any]],
    looseness: int,
    profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    target_rarity = _rarity_option(target.get("rarity"))
    target_base = _lot_base_key(target)
    target_name = _clean_trade_text(target.get("name")).lower()
    target_affixes = set(_lot_affix_keys(target, profile))
    target_uses_stat_ids = any(key.startswith("stat:") for key in target_affixes)
    comparison_profile = _comparable_lot_profile(target, looseness, profile)
    required_affixes = comparison_profile["required_affixes"]
    comparable: list[dict[str, Any]] = []

    for lot in lots:
        candidate_rarity = _rarity_option(lot.get("rarity"))
        if target_rarity and candidate_rarity != target_rarity:
            continue
        if target_rarity == "unique":
            candidate_name = _clean_trade_text(lot.get("name")).lower()
            if target_name and candidate_name != target_name:
                continue
        elif _profile_requires_base(profile) and target_base and _lot_base_key(lot) != target_base:
            continue
        if not _item_level_matches(target.get("item_level"), lot.get("item_level"), comparison_profile["level_tolerance"]):
            continue
        if required_affixes:
            candidate_affixes = set(_lot_affix_keys(lot, profile) if target_uses_stat_ids else _lot_text_affix_keys(lot))
            overlap = len(target_affixes & candidate_affixes)
            if overlap < required_affixes:
                continue
        if not _lot_matches_profile_constraints(target, lot, profile):
            continue
        similarity = _lot_similarity_details(target, lot, looseness, profile)
        if similarity["score"] < comparison_profile["similarity_threshold"]:
            continue
        comparable.append({**lot, "similarity": similarity})
    return comparable


def _parsed_item_lot(parsed: dict[str, Any]) -> dict[str, Any]:
    type_line = parsed.get("type_line") or parsed.get("display_name") or parsed.get("name") or ""
    return {
        "id": "pasted-item",
        "seller": "",
        "online": False,
        "indexed": "",
        "stash": "",
        "price_amount": None,
        "price_currency": "",
        "stack_size": 1,
        "display_name": parsed.get("display_name") or type_line,
        "name": parsed.get("name") or "",
        "type_line": type_line,
        "base_type": type_line,
        "rarity": parsed.get("rarity") or "",
        "item_level": parsed.get("item_level"),
        "identified": None,
        "corrupted": False,
        "icon": "",
        "implicit_mods": [],
        "explicit_mods": parsed.get("mods") or [],
        "rune_mods": [],
        "desecrated_mods": [],
        "stat_mods": [],
    }


def _normalize_item_listing(entry: dict[str, Any]) -> dict[str, Any] | None:
    listing = entry.get("listing") or {}
    item = entry.get("item") or {}
    price = listing.get("price") or {}
    stash = listing.get("stash") or {}
    price_type = price.get("type") or ""
    if price_type and price_type not in INSTANT_BUYOUT_PRICE_TYPES:
        return None
    amount = _to_float(price.get("amount"))
    currency = price.get("currency")
    if not stash or amount is None or not currency:
        return None
    account = listing.get("account") or {}
    indexed = listing.get("indexed") or ""
    indexed_ts = _listing_indexed_ts(indexed)
    listed_age_seconds = _listing_age_seconds(indexed) if indexed else None
    listed_age_days = listed_age_seconds / 86400 if listed_age_seconds is not None else None
    return {
        "id": entry.get("id") or item.get("id") or "",
        "seller": account.get("name") or "",
        "online": bool(account.get("online")),
        "indexed": indexed,
        "indexed_ts": indexed_ts,
        "listed_age_seconds": listed_age_seconds,
        "listed_age_days": listed_age_days,
        "stale": listed_age_seconds is not None and listed_age_seconds > MARKET_LISTING_MAX_AGE_SECONDS,
        "high_demand_age": listed_age_seconds is not None and listed_age_seconds <= MARKET_LISTING_HIGH_DEMAND_AGE_SECONDS,
        "stash": stash.get("name") or "",
        "stash_x": stash.get("x"),
        "stash_y": stash.get("y"),
        "price_amount": amount,
        "price_currency": currency,
        "price_type": price_type,
        "stack_size": _to_int(item.get("stackSize")) or 1,
        "display_name": _item_display_name(item),
        "name": _clean_trade_text(item.get("name") or ""),
        "type_line": _clean_trade_text(item.get("typeLine") or ""),
        "base_type": _clean_trade_text(item.get("baseType") or item.get("typeLine") or ""),
        "rarity": item.get("rarity") or "",
        "item_level": item.get("ilvl"),
        "identified": item.get("identified"),
        "corrupted": bool(item.get("corrupted")),
        "icon": item.get("icon") or "",
        "note": item.get("note") or "",
        "implicit_mods": _extract_mod_lines(item.get("implicitMods")),
        "explicit_mods": _extract_mod_lines(item.get("explicitMods")),
        "rune_mods": _extract_mod_lines(item.get("runeMods")),
        "desecrated_mods": _extract_mod_lines(item.get("desecratedMods")),
        "stat_mods": _item_stat_mods(item),
    }


def _currency_rates_by_id(currency_rates: dict[str, Any], target: str) -> dict[str, float]:
    target_id = _currency_id(target)
    snapshot_target = _currency_id(currency_rates.get("target") or target)
    raw_rates: dict[str, float] = {}
    if snapshot_target:
        raw_rates[snapshot_target] = 1.0
    for row in currency_rates.get("rows") or []:
        item_id = _currency_id(row.get("id"))
        value = _currency_rate_value(row)
        if item_id and value:
            raw_rates[item_id] = value
            raw_rates[str(row.get("id"))] = value
    target_value = raw_rates.get(target_id)
    if target_id == snapshot_target:
        target_value = 1.0
    if not target_value:
        return {target: 1.0, target_id: 1.0}

    rates = {target: 1.0, target_id: 1.0}
    for item_id, value in raw_rates.items():
        if value > 0:
            rates[item_id] = value / target_value
    rates[target] = 1.0
    rates[target_id] = 1.0
    return rates


def _stored_currency_rates_for_target(league: str, target: str, status: str = "any") -> dict[str, Any] | None:
    snapshots = [
        _read_history_latest_rates(
            league=league,
            category="Currency",
            target=target,
            status=status,
            history_path=HISTORY_PATH,
        ),
        _read_history_latest_rates(
            league=league,
            category="Currency",
            target="exalted",
            status=status,
            history_path=HISTORY_PATH,
        ),
    ]
    for snapshot in snapshots:
        if snapshot and snapshot.get("rows"):
            return snapshot
    return None


async def _currency_rates_for_target(league: str, target: str, status: str = "any") -> tuple[dict[str, Any], dict[str, float]]:
    stored = _stored_currency_rates_for_target(league, target, status=status)
    if stored:
        return stored, _currency_rates_by_id(stored, target)
    try:
        currency_rates = await asyncio.wait_for(
            get_category_rates(league=league, category="Currency", target=target, status=status),
            timeout=SELLER_CURRENCY_RATES_TIMEOUT,
        )
        return currency_rates, _currency_rates_by_id(currency_rates, target)
    except Exception:
        return {"rows": [], "cached": False, "target": target}, {_currency_id(target): 1.0, target: 1.0}


def _apply_target_price(lot: dict[str, Any], rates: dict[str, float], target: str) -> dict[str, Any]:
    currency = lot.get("price_currency")
    amount = _to_float(lot.get("price_amount"))
    factor = rates.get(_currency_id(currency)) or rates.get(str(currency or ""))
    lot["target"] = target
    lot["price_target"] = amount * factor if amount and factor else None
    stack_size = _to_int(lot.get("stack_size")) or 1
    lot["price_unit_target"] = lot["price_target"] / stack_size if lot.get("price_target") and stack_size > 1 else lot.get("price_target")
    return lot


def _seller_lot_price_sort_key(lot: dict[str, Any]) -> tuple[int, float]:
    price = _to_float(lot.get("price_target"))
    return (0, -price) if price is not None else (1, 0.0)


def _percentile(sorted_values: list[float], position: float) -> float | None:
    if not sorted_values:
        return None
    index = min(len(sorted_values) - 1, max(0, round((len(sorted_values) - 1) * position)))
    return sorted_values[index]


def _trim_price_outliers(values: list[float]) -> tuple[list[float], int]:
    if len(values) < 5:
        return values, 0
    q1 = _percentile(values, 0.25)
    q3 = _percentile(values, 0.75)
    if q1 is None or q3 is None:
        return values, 0
    iqr = q3 - q1
    if iqr <= 0:
        return values, 0
    low = q1 - 1.5 * iqr
    high = q3 + 1.5 * iqr
    trimmed = [value for value in values if low <= value <= high]
    return trimmed or values, len(values) - len(trimmed)


def _market_confidence(
    count: int,
    comparison: dict[str, Any] | None = None,
    stats: dict[str, Any] | None = None,
) -> str:
    mode = (comparison or {}).get("mode") or ""
    official_stat_count = int((comparison or {}).get("official_stat_count") or 0)
    avg_similarity = _to_float((stats or {}).get("avg_similarity")) or 0
    if mode == "base-only":
        if count >= 12:
            return "medium"
        if count >= SELLER_MARKET_MIN_COMPARABLES:
            return "low"
        return "insufficient"
    if count >= 8 and mode == "type-level-stat-ids" and official_stat_count >= 2 and avg_similarity >= 75:
        return "high"
    if count >= 5 and mode in {"type-level-stat-ids", "type-level-stat-ids-minus-one"} and avg_similarity >= 60:
        return "medium"
    if count >= SELLER_MARKET_MIN_COMPARABLES:
        return "low"
    return "insufficient"


def _lookup_text_key(value: Any) -> str:
    text = _clean_trade_text(value).lower()
    text = re.sub(r"[-_]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _static_entry_lookup(
    categories: dict[str, list[dict[str, str | None]]],
) -> dict[str, tuple[str, dict[str, str | None]]]:
    lookup: dict[str, tuple[str, dict[str, str | None]]] = {}
    for category, entries in categories.items():
        if category not in POE_NINJA_CATEGORY_TYPES:
            continue
        for entry in entries:
            for value in (entry.get("id"), entry.get("text"), entry.get("text_ru")):
                key = _lookup_text_key(value)
                if key:
                    lookup[key] = (category, entry)
    return lookup


def _lot_static_match(
    lot: dict[str, Any],
    lookup: dict[str, tuple[str, dict[str, str | None]]],
) -> tuple[str, dict[str, str | None]] | None:
    for value in (lot.get("base_type"), lot.get("type_line"), lot.get("display_name"), lot.get("name")):
        key = _lookup_text_key(value)
        if key and key in lookup:
            return lookup[key]
    return None


async def _stackable_market_payload(
    league: str,
    lot: dict[str, Any],
    target: str,
    status: str,
    static_lookup: dict[str, tuple[str, dict[str, str | None]]],
    category_rate_cache: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    match = _lot_static_match(lot, static_lookup)
    if not match:
        return None
    category, entry = match
    if category not in category_rate_cache:
        category_rate_cache[category] = await get_category_rates(
            league=league,
            category=category,
            target=target,
            status=status,
        )
    category_rates = category_rate_cache[category]
    row = next((item for item in category_rates.get("rows") or [] if item.get("id") == entry.get("id")), None)
    if not row:
        return None
    value = _to_float(row.get("median") if row.get("median") is not None else row.get("best"))
    if value is None:
        return None
    volume = _to_float(row.get("volume")) or 0.0
    stats = {
        "count": 0,
        "raw_count": 0,
        "outliers": 0,
        "current": value,
        "min": value,
        "median": value,
        "p25": value,
        "p75": value,
        "volume": volume,
        "change": row.get("change"),
        "confidence": "medium" if volume >= LOW_VOLUME_THRESHOLD else "low",
        "source": "poe.ninja",
        "category": category,
        "item_id": entry.get("id"),
        "unit_priced": True,
    }
    return {
        "query_id": None,
        "total": 0,
        "candidate_count": 0,
        "filtered_count": 0,
        "lots": [],
        "stats": stats,
        "looseness": 0,
        "comparison": {"mode": "poe-ninja-aggregate", "category": category, "item_id": entry.get("id")},
        "cached": bool(category_rates.get("cached")),
    }


def _empty_market_payload(
    lot: dict[str, Any],
    error: str | None = None,
    looseness: int = 2,
) -> dict[str, Any]:
    stats: dict[str, Any] = {
        "count": 0,
        "raw_count": 0,
        "outliers": 0,
        "current": None,
        "min": None,
        "median": None,
        "p25": None,
        "p75": None,
        "confidence": "insufficient",
    }
    if error:
        stats["error"] = error
    return {
        "query_id": None,
        "total": 0,
        "candidate_count": 0,
        "filtered_count": 0,
        "lots": [],
        "stats": stats,
        "looseness": looseness,
        "comparison": _comparable_lot_profile(lot, looseness),
        "cached": False,
    }


def _market_price_stats(lots: list[dict[str, Any]], seller: str) -> dict[str, Any]:
    seller_key = seller.lower()
    priced_lots = [
        lot
        for lot in lots
        if isinstance(lot.get("price_target"), float) and lot.get("seller", "").lower() != seller_key
    ]
    demand_fields = _high_demand_fields(priced_lots)
    raw_values = sorted(lot["price_target"] for lot in priced_lots)
    similarity_scores = [
        similarity["score"]
        for lot in priced_lots
        for similarity in [lot.get("similarity")]
        if isinstance(similarity, dict) and isinstance(similarity.get("score"), (int, float))
    ]
    values, outliers = _trim_price_outliers(raw_values)
    if not values:
        return {
            "count": 0,
            "raw_count": len(raw_values),
            "outliers": outliers,
            "current": None,
            "min": None,
            "median": None,
            "p25": None,
            "p75": None,
            "avg_similarity": None,
            "min_similarity": None,
            **demand_fields,
        }
    median = statistics.median(values)
    return {
        "count": len(values),
        "raw_count": len(raw_values),
        "outliers": outliers,
        "current": median,
        "min": values[0],
        "median": median,
        "p25": _percentile(values, 0.25),
        "p75": _percentile(values, 0.75),
        "avg_similarity": statistics.mean(similarity_scores) if similarity_scores else None,
        "min_similarity": min(similarity_scores) if similarity_scores else None,
        **demand_fields,
    }


def _seller_base_summaries(lots: list[dict[str, Any]], target: str, top: int = 12) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, int | None], dict[str, Any]] = {}
    for lot in lots:
        base = _clean_trade_text(lot.get("base_type") or lot.get("type_line") or lot.get("display_name"))
        price = lot.get("price_target")
        if not base or not isinstance(price, float):
            continue
        key = (base.lower(), _rarity_option(lot.get("rarity")) or "", lot.get("item_level") if isinstance(lot.get("item_level"), int) else None)
        group = groups.setdefault(
            key,
            {
                "base_type": base,
                "rarity": lot.get("rarity") or "",
                "item_level": lot.get("item_level"),
                "target": target,
                "count": 0,
                "prices": [],
                "sample_lots": [],
            },
        )
        group["count"] += 1
        group["prices"].append(price)
        if len(group["sample_lots"]) < 3:
            group["sample_lots"].append(
                {
                    "id": lot.get("id"),
                    "display_name": lot.get("display_name"),
                    "price_target": price,
                    "price_amount": lot.get("price_amount"),
                    "price_currency": lot.get("price_currency"),
                    "stash": lot.get("stash"),
                }
            )

    summaries: list[dict[str, Any]] = []
    for group in groups.values():
        values = sorted(group.pop("prices"))
        median = statistics.median(values)
        summaries.append(
            {
                **group,
                "avg": statistics.mean(values),
                "median": median,
                "min": values[0],
                "max": values[-1],
            }
        )
    summaries.sort(key=lambda item: (item["median"], item["avg"], item["max"], item["count"]), reverse=True)
    return summaries[:top]


def _verdict_for_lot(lot: dict[str, Any], market: dict[str, Any]) -> dict[str, Any]:
    seller_price = lot.get("price_unit_target") if market.get("unit_priced") else lot.get("price_target")
    current = market.get("current")
    count = market.get("count") or 0
    aggregate_source = market.get("source") == "poe.ninja"
    if not isinstance(seller_price, float) or not isinstance(current, float) or (count < 3 and not aggregate_source):
        return {"kind": "unknown", "delta_pct": None}
    delta_pct = ((seller_price - current) / current) * 100 if current else None
    if delta_pct is not None and delta_pct <= -15:
        kind = "cheap"
    elif delta_pct is not None and delta_pct >= 15:
        kind = "expensive"
    else:
        kind = "fair"
    return {"kind": kind, "delta_pct": delta_pct}


def _cache_copy(data: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(data, ensure_ascii=False))


def _seller_cache_key(league: str, seller: str, status: str) -> tuple[str, str, str]:
    return (league, seller.strip().lower(), status)


async def _get_seller_lots_snapshot(league: str, seller: str, status: str) -> dict[str, Any]:
    cache_key = _seller_cache_key(league, seller, status)
    cached = SELLER_LOTS_CACHE.get(cache_key)
    if cached and time.time() - cached["created_ts"] < SELLER_LOTS_CACHE_TTL:
        snapshot = _cache_copy(cached["data"])
        snapshot["cached"] = True
        return snapshot

    seller_search = await _post_search(league, _seller_lots_query(seller, "", status))
    seller_items = await _fetch_trade_items(
        seller_search.get("result") or [],
        seller_search.get("id") or "",
        limit=SELLER_LOTS_FETCH_LIMIT,
    )
    lots = [_normalize_item_listing(item) for item in seller_items]
    lots = [lot for lot in lots if lot]
    snapshot = {
        "created_ts": time.time(),
        "league": league,
        "seller": seller,
        "status": status,
        "query_id": seller_search.get("id"),
        "total": seller_search.get("total") or len(lots),
        "fetched_total": len(lots),
        "lots": lots,
        "cached": False,
    }
    SELLER_LOTS_CACHE[cache_key] = {"created_ts": time.time(), "data": snapshot}
    return _cache_copy(snapshot)


async def _fetch_similar_market(
    league: str,
    lot: dict[str, Any],
    seller: str,
    target: str,
    status: str,
    rates: dict[str, float],
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rarity = _rarity_option(lot.get("rarity"))
    looseness_steps = [0] if rarity == "unique" else [0, 1, 2]
    last_payload: dict[str, Any] = {}
    for looseness in looseness_steps:
        comparison = _comparable_lot_profile(lot, looseness, profile)
        try:
            market_search = await _post_search(league, _similar_lots_query(lot, status, looseness=looseness, profile=profile))
        except httpx.HTTPStatusError as exc:
            last_payload = _empty_market_payload(lot, f"search failed: {exc.response.status_code}", looseness)
            await asyncio.sleep(DEFAULT_RATE_LIMIT_DELAY)
            continue
        except (httpx.TimeoutException, asyncio.TimeoutError):
            last_payload = _empty_market_payload(lot, "market search timeout", looseness)
            await asyncio.sleep(DEFAULT_RATE_LIMIT_DELAY)
            continue
        market_items = await _fetch_trade_items(
            market_search.get("result") or [],
            market_search.get("id") or "",
            limit=SELLER_MARKET_FETCH_LIMIT,
        )
        normalized_lots = [item for item in (_normalize_item_listing(item) for item in market_items) if item]
        stale_count = sum(1 for item in normalized_lots if _is_stale_listing(item))
        market_lots = [
            _apply_target_price(item, rates, target)
            for item in normalized_lots
            if not _is_stale_listing(item)
        ]
        comparable_lots = _filter_comparable_lots(lot, market_lots, looseness, profile)
        stats = _market_price_stats(comparable_lots, seller)
        stats["stale_count"] = stale_count
        stats["confidence"] = _market_confidence(stats.get("count", 0), comparison, stats)
        last_payload = {
            "query_id": market_search.get("id"),
            "total": market_search.get("total") or len(normalized_lots),
            "candidate_count": len(market_lots),
            "filtered_count": len(comparable_lots),
            "lots": comparable_lots,
            "stats": stats,
            "looseness": looseness,
            "comparison": comparison,
        }
        if stats.get("count", 0) >= SELLER_MARKET_MIN_COMPARABLES:
            return last_payload
        await asyncio.sleep(DEFAULT_RATE_LIMIT_DELAY)
    return last_payload or _empty_market_payload(lot)


async def _get_cached_similar_market(
    league: str,
    lot: dict[str, Any],
    seller: str,
    target: str,
    status: str,
    rates: dict[str, float],
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    profile = profile or _manual_stat_profile()
    market_key = (
        league,
        status,
        target,
        seller.strip().lower(),
        lot.get("name") if lot.get("rarity") == "Unique" else "",
        lot.get("base_type"),
        lot.get("rarity"),
        lot.get("item_level") // 5 if isinstance(lot.get("item_level"), int) else None,
        _lot_affix_keys(lot, profile),
        profile.get("preferred_stat_ids") or (),
        profile.get("ignored_stat_ids") or (),
        profile.get("base_mode") or "default",
        bool(profile.get("base_only")),
        profile.get("tier_stat_ids") or (),
        tuple(
            (stat_id, value_range.get("min"), value_range.get("max"))
            for stat_id, value_range in sorted((profile.get("stat_value_ranges") or {}).items())
        ),
    )
    cached = SELLER_MARKET_CACHE.get(market_key)
    if cached and time.time() - cached["created_ts"] < SELLER_MARKET_CACHE_TTL:
        payload = _cache_copy(cached["data"])
        payload["cached"] = True
        return payload
    payload = await _fetch_similar_market(league, lot, seller, target, status, rates, profile)
    payload["cached"] = False
    SELLER_MARKET_CACHE[market_key] = {"created_ts": time.time(), "data": payload}
    return _cache_copy(payload)


async def get_seller_lots_analysis(
    league: str,
    seller: str,
    text: str = "",
    target: str = "exalted",
    status: str = "any",
    limit: int = 10,
    analyze: bool = True,
    preferred_stat_ids: Any = None,
    ignored_stat_ids: Any = None,
    base_mode: Any = None,
    tier_stat_ids: Any = None,
    stat_value_ranges: Any = None,
    base_only: Any = None,
) -> dict[str, Any]:
    seller = seller.strip()
    text = text.strip()
    limit = max(1, min(limit, SELLER_LOTS_FETCH_LIMIT))
    if not seller:
        raise ValueError("seller is required")
    profile = _manual_stat_profile(preferred_stat_ids, ignored_stat_ids, base_mode, tier_stat_ids, stat_value_ranges, base_only)

    started = time.monotonic()
    seller_snapshot = await asyncio.wait_for(
        _get_seller_lots_snapshot(league, seller, status),
        timeout=SELLER_SNAPSHOT_TIMEOUT,
    )
    all_lots = list(seller_snapshot.get("lots") or [])

    currency_rates, rates = await _currency_rates_for_target(league, target, status="any")
    try:
        static_lookup = _static_entry_lookup(await asyncio.wait_for(get_trade_static(), timeout=SELLER_CURRENCY_RATES_TIMEOUT))
    except (asyncio.TimeoutError, httpx.HTTPError):
        static_lookup = {}
    category_rate_cache: dict[str, dict[str, Any]] = {"Currency": currency_rates}
    for lot in all_lots:
        _apply_target_price(lot, rates, target)
    all_lots.sort(key=_seller_lot_price_sort_key)

    filtered_lots = all_lots
    if text:
        lowered = text.lower()
        filtered_lots = [lot for lot in all_lots if lowered in _listing_text_blob(lot)]
    matched_total = len(filtered_lots)
    base_summary = _seller_base_summaries(filtered_lots, target)
    lots = filtered_lots[:limit]

    analysis_timed_out = False
    if analyze:
        for lot in lots:
            if time.monotonic() - started >= SELLER_ANALYSIS_BUDGET:
                analysis_timed_out = True
                market = _empty_market_payload(lot, "analysis budget exceeded")
            else:
                remaining = max(1.0, SELLER_ANALYSIS_BUDGET - (time.monotonic() - started))
                timeout = min(SELLER_MARKET_PER_LOT_TIMEOUT, remaining)
                try:
                    market = await asyncio.wait_for(
                        _stackable_market_payload(league, lot, target, status, static_lookup, category_rate_cache),
                        timeout=min(SELLER_CURRENCY_RATES_TIMEOUT, timeout),
                    )
                    if market is None:
                        market = await asyncio.wait_for(
                            _get_cached_similar_market(league, lot, seller, target, status, rates, profile),
                            timeout=timeout,
                        )
                except (asyncio.TimeoutError, httpx.TimeoutException):
                    analysis_timed_out = True
                    market = _empty_market_payload(lot, "market analysis timeout")
                except Exception as exc:
                    market = _empty_market_payload(lot, str(exc))
            lot["market"] = {
                "query_id": market.get("query_id"),
                "total": market.get("total"),
                "candidate_count": market.get("candidate_count"),
                "filtered_count": market.get("filtered_count"),
                "cached": market.get("cached", False),
                "comparison": market.get("comparison"),
                **market.get("stats", {}),
            }
            lot["verdict"] = _verdict_for_lot(lot, lot["market"])
    else:
        for lot in lots:
            market = _empty_market_payload(lot)
            lot["market"] = {"pending": True, **market.get("stats", {}), "comparison": market.get("comparison")}
            lot["verdict"] = {"kind": "unknown", "delta_pct": None}

    return {
        "league": league,
        "seller": seller,
        "query": text,
        "target": target,
        "status": status,
        "query_id": seller_snapshot.get("query_id"),
        "total": seller_snapshot.get("total") or len(lots),
        "matched_total": matched_total,
        "fetched_total": seller_snapshot.get("fetched_total") or len(lots),
        "cached": seller_snapshot.get("cached", False),
        "created_ts": seller_snapshot.get("created_ts"),
        "analysis_timed_out": analysis_timed_out,
        "analysis_pending": not analyze,
        "elapsed_seconds": round(time.monotonic() - started, 2),
        "lots": lots,
        "base_summary": base_summary,
        "source": "trade2/search+fetch",
        "search_mode": "cache-filter" if text else "account-cache",
        "basis": "instant buyout stash listings only",
    }


async def get_seller_lot_market(
    league: str,
    seller: str,
    lot_id: str,
    target: str = "exalted",
    status: str = "any",
    preferred_stat_ids: Any = None,
    ignored_stat_ids: Any = None,
    base_mode: Any = None,
    tier_stat_ids: Any = None,
    stat_value_ranges: Any = None,
    base_only: Any = None,
) -> dict[str, Any]:
    seller = seller.strip()
    profile = _manual_stat_profile(preferred_stat_ids, ignored_stat_ids, base_mode, tier_stat_ids, stat_value_ranges, base_only)
    seller_snapshot = await asyncio.wait_for(
        _get_seller_lots_snapshot(league, seller, status),
        timeout=SELLER_SNAPSHOT_TIMEOUT,
    )
    lot = next((item for item in seller_snapshot.get("lots") or [] if item.get("id") == lot_id), None)
    if not lot:
        raise ValueError("lot not found in seller cache")
    currency_rates, rates = await _currency_rates_for_target(league, target, status="any")
    _apply_target_price(lot, rates, target)
    try:
        try:
            static_lookup = _static_entry_lookup(await asyncio.wait_for(get_trade_static(), timeout=SELLER_CURRENCY_RATES_TIMEOUT))
        except (asyncio.TimeoutError, httpx.HTTPError):
            static_lookup = {}
        market = await asyncio.wait_for(
            _stackable_market_payload(
                league,
                lot,
                target,
                status,
                static_lookup,
                {"Currency": currency_rates},
            ),
            timeout=SELLER_CURRENCY_RATES_TIMEOUT,
        )
        if market is None:
            market = await asyncio.wait_for(
                _get_cached_similar_market(league, lot, seller, target, status, rates, profile),
                timeout=SELLER_MARKET_PER_LOT_TIMEOUT,
            )
    except (asyncio.TimeoutError, httpx.TimeoutException):
        market = _empty_market_payload(lot, "market analysis timeout")
    lot_market = {
        "query_id": market.get("query_id"),
        "total": market.get("total"),
        "candidate_count": market.get("candidate_count"),
        "filtered_count": market.get("filtered_count"),
        "cached": market.get("cached", False),
        "comparison": market.get("comparison"),
        **market.get("stats", {}),
    }
    return {
        "lot_id": lot_id,
        "target": target,
        "price_target": lot.get("price_target"),
        "market": lot_market,
        "verdict": _verdict_for_lot(lot, lot_market),
        "sample_lots": (market.get("lots") or [])[:10],
    }


async def get_pasted_item_market(
    league: str,
    text: str,
    target: str = "exalted",
    status: str = "any",
) -> dict[str, Any]:
    parsed = parse_item_text(text)
    lot = _parsed_item_lot(parsed)
    if not lot.get("base_type"):
        market = _empty_market_payload(lot, "item text has no base type")
        return {
            "schema_version": "poe2-pasted-item-market/v1",
            "league": league,
            "target": target,
            "status": status,
            "parsed": parsed,
            "market": {**market.get("stats", {}), "comparison": market.get("comparison")},
            "sample_lots": [],
            "source": "pasted-text",
        }

    _, rates = await _currency_rates_for_target(league, target, status="any")

    try:
        market = await asyncio.wait_for(
            _fetch_similar_market(league, lot, "", target, status, rates),
            timeout=SELLER_MARKET_PER_LOT_TIMEOUT * 2,
        )
    except (asyncio.TimeoutError, httpx.TimeoutException):
        market = _empty_market_payload(lot, "market analysis timeout")
    except Exception as exc:
        market = _empty_market_payload(lot, str(exc))

    lot_market = {
        "query_id": market.get("query_id"),
        "total": market.get("total"),
        "candidate_count": market.get("candidate_count"),
        "filtered_count": market.get("filtered_count"),
        "cached": market.get("cached", False),
        "comparison": market.get("comparison"),
        **market.get("stats", {}),
    }
    return {
        "schema_version": "poe2-pasted-item-market/v1",
        "league": league,
        "target": target,
        "status": status,
        "parsed": parsed,
        "market": lot_market,
        "sample_lots": (market.get("lots") or [])[:10],
        "source": "trade2/search+fetch",
    }

def _rate_stats(rows: list[dict[str, Any]], item_id: str) -> dict[str, Any]:
    ratios = [row["ratio"] for row in rows if row.get("have_currency") == item_id and isinstance(row.get("ratio"), float)]
    if not ratios:
        return {"best": None, "median": None, "offers": 0, "volume": 0}
    volume = 0
    for row in rows:
        if row.get("have_currency") == item_id:
            try:
                volume += float(row.get("have_amount") or 0)
            except (TypeError, ValueError):
                pass
    return {
        "best": max(ratios),
        "median": statistics.median(ratios),
        "offers": len(ratios),
        "volume": volume,
    }


def _chunked(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def _target_factor(core: dict[str, Any], target: str) -> float | None:
    primary = core.get("primary")
    if target == primary:
        return 1.0
    rates = core.get("rates") or {}
    value = rates.get(target)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _price_sparkline_from_change(data: list[Any], current_value: float | None) -> list[float]:
    try:
        current = float(current_value or 0)
    except (TypeError, ValueError):
        return []
    if current <= 0:
        return []
    changes = []
    for point in data:
        try:
            change = float(point)
        except (TypeError, ValueError):
            continue
        if change <= -99.9:
            continue
        changes.append(change)
    if len(changes) < 2:
        return []
    last_factor = 1 + (changes[-1] / 100)
    if last_factor <= 0:
        return []
    baseline = current / last_factor
    return [baseline * (1 + change / 100) for change in changes]


def normalize_poe_ninja_overview(payload: dict[str, Any], target: str) -> dict[str, Any]:
    factor = _target_factor(payload.get("core") or {}, target)
    if factor is None:
        return {"rows": [], "target_supported": False}
    rows = []
    for line in payload.get("lines") or []:
        primary_value = line.get("primaryValue")
        volume_primary = line.get("volumePrimaryValue")
        try:
            value = float(primary_value) * factor
        except (TypeError, ValueError):
            value = None
        try:
            volume = float(volume_primary) * factor
        except (TypeError, ValueError):
            volume = 0
        sparkline = line.get("sparkline") or {}
        rows.append(
            {
                "id": line.get("id"),
                "best": value,
                "median": value,
                "offers": 0,
                "volume": volume,
                "change": sparkline.get("totalChange"),
                "sparkline": _price_sparkline_from_change(sparkline.get("data") or [], value),
                "sparkline_kind": "price",
                "max_volume_currency": line.get("maxVolumeCurrency"),
                "max_volume_rate": line.get("maxVolumeRate"),
            }
        )
    return {"rows": rows, "target_supported": True}


async def _get_poe_ninja_rates(league: str, category: str, target: str) -> dict[str, Any] | None:
    category_type = POE_NINJA_CATEGORY_TYPES.get(category)
    if not category_type:
        return None
    async with outbound_httpx_client(headers=_headers(), timeout=30) as client:
        response = await client.get(
            f"{BASE_URL}/poe2/api/economy/exchange/current/overview",
            params={"league": league, "type": category_type},
        )
        response.raise_for_status()
    normalized = normalize_poe_ninja_overview(response.json(), target)
    if not normalized["target_supported"]:
        return None
    return normalized


def build_category_meta(categories: dict[str, list[dict[str, str | None]]]) -> list[dict[str, Any]]:
    return [
        {
            "id": category_id,
            "label": category_id,
            "label_ru": CATEGORY_RU.get(category_id, category_id),
            "count": len(entries),
            "icon": next((entry.get("image") for entry in entries if entry.get("image")), None),
        }
        for category_id, entries in categories.items()
        if entries
    ]


def build_trade_advice(
    category: str,
    rows: list[dict[str, Any]],
    target: str,
    snapshot_ts: float | None = None,
) -> list[dict[str, Any]]:
    if category != "Delirium":
        if category == "Fragments":
            return [
                {
                    "kind": "note",
                    "title_ru": "Проходки требуют ручной модели",
                    "title_en": "Boss entry items need a manual model",
                    "message_ru": "Цены проходок показаны, но цепочки фрагмент -> приглашение пока не рассчитаны: нужны точные рецепты/составы для каждого босса.",
                    "message_en": "Prices are shown, but fragment-to-invitation chains are not calculated yet: each boss needs exact recipe inputs.",
                }
            ]
        return []

    by_id = {row["id"]: row for row in rows}
    advice = []
    for source_index, source in enumerate(EMOTION_CHAIN):
        source_row = by_id.get(source)
        if not source_row:
            continue
        for result_index in range(source_index + 1, len(EMOTION_CHAIN)):
            result = EMOTION_CHAIN[result_index]
            result_row = by_id.get(result)
            if not result_row:
                continue
            path_steps = result_index - source_index
            input_count = 3**path_steps
            path_advice = _build_emotion_path_advice(
                source=source,
                result=result,
                source_row=source_row,
                result_row=result_row,
                input_count=input_count,
                path_steps=path_steps,
                target=target,
            )
            if path_advice:
                advice.append(path_advice)
    enriched_advice = enrich_trade_advice(advice, rows, snapshot_ts=snapshot_ts)
    filtered_advice = filter_dominated_emotion_paths(enriched_advice)
    return rank_opportunities(filtered_advice)


def _build_emotion_path_advice(
    source: str,
    result: str,
    source_row: dict[str, Any],
    result_row: dict[str, Any],
    input_count: int,
    path_steps: int,
    target: str,
) -> dict[str, Any] | None:
    source_value = source_row.get("median")
    result_value = result_row.get("median")
    if source_value is None or result_value is None:
        return None
    craft_cost = source_value * input_count
    profit = result_value - craft_cost
    margin = profit / craft_cost if craft_cost else 0
    try:
        source_volume = float(source_row.get("volume") or 0)
    except (TypeError, ValueError):
        source_volume = 0
    try:
        result_volume = float(result_row.get("volume") or 0)
    except (TypeError, ValueError):
        result_volume = 0
    min_volume = min(source_volume, result_volume)
    low_volume = min_volume < LOW_VOLUME_THRESHOLD
    if margin >= SIGNAL_MARGIN_THRESHOLD and not low_volume:
        severity = "signal"
        title_ru = "Сигнал"
        title_en = "Signal"
        risk_ru = "Объем достаточный, маржа заметная."
        risk_en = "Volume is acceptable and margin is meaningful."
    elif profit > 0 and margin >= WEAK_MARGIN_THRESHOLD:
        severity = "weak"
        title_ru = "Слабый сигнал"
        title_en = "Weak signal"
        risk_ru = "Есть расчетная прибыль, но проверь стакан и свежесть цены."
        risk_en = "Estimated profit exists, but check the order book and price freshness."
        if low_volume:
            risk_ru = "Объем низкий: проверь стакан вручную перед сделкой."
            risk_en = "Low volume: check the order book manually before trading."
    else:
        severity = "watch"
        title_ru = "Наблюдать"
        title_en = "Watch"
        risk_ru = "Маржа слишком мала или отрицательная для действия."
        risk_en = "Margin is too small or negative for action."
    source_name_ru = source_row.get("text_ru") or source_row.get("text") or source
    result_name_ru = result_row.get("text_ru") or result_row.get("text") or result
    source_name_en = source_row.get("text") or source_row.get("text_ru") or source
    result_name_en = result_row.get("text") or result_row.get("text_ru") or result
    return {
        "kind": "emotion_path",
        "severity": severity,
        "source": source,
        "result": result,
        "path_steps": path_steps,
        "input_count": input_count,
        "source_name_ru": source_name_ru,
        "result_name_ru": result_name_ru,
        "source_name_en": source_name_en,
        "result_name_en": result_name_en,
        "craft_cost": craft_cost,
        "result_value": result_value,
        "profit": profit,
        "margin": margin,
        "source_volume": source_volume,
        "result_volume": result_volume,
        "min_volume": min_volume,
        "low_volume": low_volume,
        "source_sparkline": source_row.get("sparkline") or [],
        "result_sparkline": result_row.get("sparkline") or [],
        "basis_ru": "График конечной позиции за 7 дней.",
        "basis_en": "7-day chart of the result item.",
        "target": target,
        "title_ru": title_ru,
        "title_en": title_en,
        "message_ru": (
            f"{input_count} x {source_name_ru} -> {result_name_ru} "
            f"({path_steps} шаг.): "
            f"прибыль {profit:.4f} {target}, маржа {margin:.1%}, "
            f"минимальный объем {min_volume:.1f}. {risk_ru}"
        ),
        "message_en": (
            f"{input_count} x {source_name_en} -> {result_name_en} "
            f"({path_steps} step{'s' if path_steps != 1 else ''}): "
            f"profit {profit:.4f} {target}, margin {margin:.1%}, "
            f"minimum volume {min_volume:.1f}. {risk_en}"
        ),
    }


def read_history(*args, **kwargs):
    kwargs.setdefault("history_path", HISTORY_PATH)
    return read_market_history(*args, **kwargs)

def read_latest_rates(league: str, category: str, target: str = "exalted", status: str = "any"):  # noqa: E302
    snapshot = _read_history_latest_rates(
        league=league,
        category=category,
        target=target,
        status=status,
        history_path=HISTORY_PATH,
    )
    if snapshot and category == ITEM_BASE_MARKET_CATEGORY:
        rows = snapshot.get("rows") or []
        recent_demand_by_id = _item_base_market_recent_demand_map(
            league=league,
            target=target,
            status=status,
            item_ids={str(row.get("id") or "") for row in rows},
        )
        snapshot["rows"] = _enrich_item_base_market_recent_demand_rows(rows, recent_demand_by_id)
    if snapshot and "advice" not in snapshot:
        snapshot["advice"] = build_trade_advice(category, snapshot.get("rows") or [], target, snapshot_ts=snapshot.get("created_ts"))
    if snapshot and "recipes" not in snapshot:
        snapshot["recipes"] = analyze_recipes(category, snapshot.get("rows") or [], target, snapshot_ts=snapshot.get("created_ts"))
    if snapshot:
        for row in snapshot.get("rows") or []:
            if "execution" not in row:
                row["execution"] = execution_quality(row, snapshot_ts=snapshot.get("created_ts"))
    return snapshot


def read_item_history(
    league: str,
    category: str,
    item_id: str,
    target: str = "exalted",
    status: str = "any",
    metric: str = "price",
    limit: int = 1500,
):  # noqa: E302
    return _read_history_item(
        league=league,
        category=category,
        target=target,
        status=status,
        item_id=item_id,
        metric=metric,
        limit=limit,
        history_path=HISTORY_PATH,
    )
