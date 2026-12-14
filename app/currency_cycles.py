from __future__ import annotations

import asyncio
import math
import re
import time
from collections.abc import Awaitable, Callable
from statistics import median
from typing import Any

from app.config import DEFAULT_RATE_LIMIT_DELAY
from app.trade.cache import SQLiteCacheManager
from app.trade2 import get_exchange_offers_many

DEFAULT_CYCLE_FEE_PCT = 0.003
DEFAULT_CYCLE_MIN_MARGIN = 0.001
DEFAULT_CYCLE_MIN_VOLUME = 1.0
DEFAULT_CYCLE_LIMIT = 30
DEFAULT_NEAR_CYCLE_LIMIT = 6
DEFAULT_PAIR_TIMEOUT_SECONDS = 12.0
MAX_CYCLE_STEPS = 5
MAX_CYCLE_TARGETS = 8
EDGE_CACHE_TTL_SECONDS = 120
PRICE_OUTLIER_RATIO = 1.15

ExchangeFetcher = Callable[..., Awaitable[dict[str, Any]]]


def _positive_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _non_negative_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _clean_currency_id(value: Any) -> str:
    return str(value or "").strip().lower()


def _extract_retry_after_seconds(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    if response is not None:
        headers = getattr(response, "headers", None) or {}
        retry_after = headers.get("Retry-After") or headers.get("retry-after")
        parsed = _positive_float(retry_after)
        if parsed is not None:
            return parsed
    match = re.search(r"retry[- ]after[:\s]+(\d+(?:\.\d+)?)", str(exc), flags=re.IGNORECASE)
    if match:
        return _positive_float(match.group(1))
    return None


def _is_rate_limit_error(exc: Exception) -> bool:
    response = getattr(exc, "response", None)
    if response is not None and getattr(response, "status_code", None) == 429:
        return True
    text = str(exc).lower()
    return "429" in text or "rate limit" in text or "retry-after" in text or "too many requests" in text


def normalize_cycle_targets(
    base: str,
    targets: list[str] | tuple[str, ...] | None,
    *,
    max_targets: int = MAX_CYCLE_TARGETS,
) -> list[str]:
    ordered: list[str] = []
    cap = max(2, min(MAX_CYCLE_TARGETS, int(max_targets or MAX_CYCLE_TARGETS)))
    for value in [base, *(targets or [])]:
        currency_id = _clean_currency_id(value)
        if currency_id and currency_id not in ordered:
            ordered.append(currency_id)
            if len(ordered) >= cap:
                break
    return ordered


def _edge_from_row(row: dict[str, Any], have: str, want: str, fee_pct: float) -> dict[str, Any] | None:
    ratio = _positive_float(row.get("ratio"))
    if ratio is None:
        return None
    raw_stock = row.get("stock")
    if raw_stock is not None and raw_stock != "":
        stock_num = _non_negative_float(raw_stock)
        if stock_num is None or stock_num <= 0:
            return None
        stock: float | None = stock_num
        stock_known = True
    else:
        stock = None
        stock_known = False

    have_amount = _positive_float(row.get("have_amount"))
    want_amount = _positive_float(row.get("want_amount"))
    lot_feasible = stock_known and (want_amount is None or stock + 1e-9 >= want_amount)
    available_to = stock if stock_known else None
    available_from = (available_to / ratio) if (available_to is not None and ratio) else None
    fee_multiplier = max(0.0, 1.0 - max(0.0, fee_pct))
    online_val = row.get("online")
    return {
        "from": have,
        "to": want,
        "rate": ratio,
        "raw_rate": ratio,
        "effective_rate": ratio * fee_multiplier,
        "fee_pct": max(0.0, fee_pct),
        "available_from": available_from,
        "available_to": available_to,
        "min_trade_from": have_amount,
        "min_trade_to": want_amount,
        "stock": stock,
        "stock_known": stock_known,
        "lot_feasible": lot_feasible,
        "online": bool(online_val) if online_val is not None else None,
        "seller": row.get("seller") or "",
        "indexed": row.get("indexed") or "",
    }


def _apply_fee_to_edges(edges: list[dict[str, Any]], fee_pct: float) -> list[dict[str, Any]]:
    clean_fee = max(0.0, float(fee_pct or 0.0))
    fee_multiplier = max(0.0, 1.0 - clean_fee)
    adjusted: list[dict[str, Any]] = []
    for edge in edges:
        raw_rate = _positive_float(edge.get("raw_rate")) or _positive_float(edge.get("rate"))
        if raw_rate is None:
            continue
        item = dict(edge)
        item["raw_rate"] = raw_rate
        item["rate"] = raw_rate
        item["fee_pct"] = clean_fee
        item["effective_rate"] = raw_rate * fee_multiplier
        if _positive_float(edge.get("second_best_raw_rate")):
            item["second_best_rate"] = float(edge["second_best_raw_rate"]) * fee_multiplier
        if _positive_float(edge.get("median_raw_rate")):
            item["median_rate"] = float(edge["median_raw_rate"]) * fee_multiplier
        adjusted.append(item)
    return adjusted


def best_exchange_edge(
    payload: dict[str, Any],
    *,
    have: str,
    want: str,
    fee_pct: float = DEFAULT_CYCLE_FEE_PCT,
    min_volume: float = DEFAULT_CYCLE_MIN_VOLUME,
) -> dict[str, Any] | None:
    candidates: list[dict[str, Any]] = []
    for row in payload.get("rows") or []:
        row_have = _clean_currency_id(row.get("have_currency"))
        row_want = _clean_currency_id(row.get("want_currency"))
        if row_have != have or row_want != want:
            continue
        edge = _edge_from_row(row, have, want, fee_pct)
        if edge:
            candidates.append(edge)
    if not candidates:
        return None

    online_liquid = [
        edge
        for edge in candidates
        if edge.get("online") is not False
        and edge.get("stock_known", True)
        and edge.get("lot_feasible", True)
        and (edge.get("available_from") or 0) >= min_volume
    ]
    feasible_liquid = [
        edge
        for edge in candidates
        if edge.get("stock_known", True)
        and edge.get("lot_feasible", True)
        and (edge.get("available_from") or 0) >= min_volume
    ]
    liquid = [edge for edge in candidates if (edge.get("available_from") or 0) >= min_volume]
    feasible = [edge for edge in candidates if edge.get("stock_known", True) and edge.get("lot_feasible", True)]
    pool = online_liquid or feasible_liquid or liquid or feasible or candidates
    pool_sorted = sorted(pool, key=lambda edge: edge["effective_rate"], reverse=True)
    selected = dict(pool_sorted[0])

    all_sorted = sorted(candidates, key=lambda edge: edge["effective_rate"], reverse=True)
    second_candidate = pool_sorted[1] if len(pool_sorted) >= 2 else (all_sorted[1] if len(all_sorted) >= 2 else None)
    second_best_raw = second_candidate["raw_rate"] if second_candidate else None
    top_raw_rates = [edge["raw_rate"] for edge in all_sorted[:5]]
    median_raw = float(median(top_raw_rates)) if top_raw_rates else selected["raw_rate"]
    price_outlier = bool(second_best_raw and selected["raw_rate"] > second_best_raw * PRICE_OUTLIER_RATIO)

    selected["offer_count"] = len(candidates)
    selected["liquid_offer_count"] = len(feasible_liquid)
    selected["total"] = payload.get("total") or len(candidates)
    avail_from = _positive_float(selected.get("available_from"))
    selected["low_volume"] = avail_from is None or avail_from < min_volume
    selected["second_best_raw_rate"] = second_best_raw
    selected["second_best_rate"] = second_candidate["effective_rate"] if second_candidate else None
    selected["median_raw_rate"] = median_raw
    selected["median_rate"] = median_raw * max(0.0, 1.0 - max(0.0, fee_pct))
    selected["price_outlier"] = price_outlier
    return selected


def _simulate_discrete_cycle(
    next_steps: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if not next_steps:
        return None
    if not all(
        _positive_float(step.get("min_trade_from")) is not None
        and _positive_float(step.get("min_trade_to")) is not None
        for step in next_steps
    ):
        return None

    first = next_steps[0]
    first_in = float(first["min_trade_from"])
    first_out = float(first["min_trade_to"])
    first_avail_to = _positive_float(first.get("available_to"))
    if first_avail_to is None:
        first_avail_from = _positive_float(first.get("available_from"))
        if first_avail_from is not None:
            first_avail_to = first_avail_from * float(first.get("raw_rate") or first.get("rate") or first["effective_rate"])
    if first_avail_to is None:
        return None

    max_k0 = int(math.floor((first_avail_to + 1e-9) / first_out))
    if max_k0 < 1:
        return {
            "feasible": False,
            "profitable": False,
            "start_amount": first_in,
            "finish_amount": 0.0,
            "profit": -first_in,
            "margin": -1.0,
            "leftovers": [],
            "steps": [],
            "max_feasible_start": 0.0,
        }

    # Build exact tight candidate starting lot multipliers k0 by propagating each step's
    # minimum (1 lot) and maximum (stock-capped) lot counts backwards to step 0.
    candidate_set: set[int] = {1, max_k0}
    if max_k0 <= 128:
        candidate_set.update(range(1, max_k0 + 1))
    else:
        step_stride = max(1, max_k0 // 64)
        candidate_set.update(range(1, min(33, max_k0 + 1)))
        candidate_set.update(range(1, max_k0 + 1, step_stride))

    for step_idx in range(1, len(next_steps)):
        step = next_steps[step_idx]
        lot_in = float(step["min_trade_from"])
        lot_out = float(step["min_trade_to"])
        avail_to = _positive_float(step.get("available_to"))
        if avail_to is None:
            avail_from = _positive_float(step.get("available_from"))
            if avail_from is not None:
                avail_to = avail_from * float(step.get("raw_rate") or step.get("rate") or step["effective_rate"])
        max_lots_step = int(math.floor((avail_to + 1e-9) / lot_out)) if avail_to is not None else 0
        target_lot_counts = {1}
        if max_lots_step >= 1:
            target_lot_counts.add(max_lots_step)
            if max_lots_step > 2:
                target_lot_counts.add(max_lots_step // 2)
        for lot_count in target_lot_counts:
            needed = lot_count * lot_in
            valid = True
            for back_idx in range(step_idx - 1, -1, -1):
                prev = next_steps[back_idx]
                prev_in = float(prev["min_trade_from"])
                prev_out = float(prev["min_trade_to"])
                prev_fee = max(0.0, float(prev.get("fee_pct") or 0.0))
                prev_net_out = prev_out * max(0.0, 1.0 - prev_fee)
                if prev_net_out <= 0:
                    valid = False
                    break
                prev_lots = int(math.ceil((needed - 1e-12) / prev_net_out))
                if back_idx == 0:
                    if 1 <= prev_lots <= max_k0:
                        candidate_set.add(prev_lots)
                else:
                    needed = prev_lots * prev_in
            if not valid:
                continue

    candidates_k0 = sorted(k for k in candidate_set if 1 <= k <= max_k0)

    def run_for_k0(k0: int) -> dict[str, Any]:
        start_amount = k0 * first_in
        balance = start_amount
        step_runs: list[dict[str, Any]] = []
        leftovers: list[dict[str, Any]] = []
        feasible = True

        for idx, step in enumerate(next_steps):
            lot_in = float(step["min_trade_from"])
            lot_out = float(step["min_trade_to"])
            fee_pct = max(0.0, float(step.get("fee_pct") or 0.0))
            fee_mult = max(0.0, 1.0 - fee_pct)
            avail_to = _positive_float(step.get("available_to"))
            if avail_to is None:
                avail_from = _positive_float(step.get("available_from"))
                if avail_from is not None:
                    avail_to = avail_from * float(step.get("raw_rate") or step.get("rate") or step["effective_rate"])
            max_lots_stock = int(math.floor((avail_to + 1e-9) / lot_out)) if avail_to is not None else 0
            affordable_lots = int(math.floor((balance + 1e-9) / lot_in))
            lots = min(affordable_lots, max_lots_stock)
            if idx == 0:
                lots = min(lots, k0)
            if lots < 1:
                feasible = False
                step_runs.append(
                    {
                        "lots": 0,
                        "amount_in": 0.0,
                        "amount_out": 0.0,
                        "leftover_in": balance,
                    }
                )
                balance = 0.0
                break
            spent = lots * lot_in
            leftover = max(0.0, balance - spent)
            if idx > 0 and leftover > 1e-9:
                leftovers.append({"currency": step["from"], "amount": leftover})
            received = lots * lot_out * fee_mult
            step_runs.append(
                {
                    "lots": lots,
                    "amount_in": spent,
                    "amount_out": received,
                    "leftover_in": leftover if idx > 0 else 0.0,
                }
            )
            balance = received

        finish_amount = balance if feasible else 0.0
        profit = finish_amount - start_amount if feasible else -start_amount
        margin = (profit / start_amount) if (feasible and start_amount > 0) else -1.0
        return {
            "feasible": feasible,
            "profitable": feasible and profit > 0,
            "start_amount": start_amount,
            "finish_amount": finish_amount,
            "profit": profit,
            "margin": margin,
            "leftovers": leftovers,
            "steps": step_runs,
        }

    runs = [run_for_k0(k0) for k0 in candidates_k0]
    feasible_runs = [run for run in runs if run["feasible"]]
    if not feasible_runs:
        fallback = runs[0]
        fallback["max_feasible_start"] = 0.0
        return fallback

    best = max(feasible_runs, key=lambda run: (run["profit"], run["margin"], -len(run["leftovers"])))
    best["max_feasible_start"] = max(run["start_amount"] for run in feasible_runs)
    best["min_feasible_start"] = min(run["start_amount"] for run in feasible_runs)
    return best


def _evaluate_cycle(
    full_route: list[str],
    next_steps: list[dict[str, Any]],
    *,
    min_margin: float,
) -> dict[str, Any]:
    cum_in = 1.0
    raw_cum = 1.0
    max_start_candidates: list[float] = []
    min_start_candidates: list[float] = []
    has_zero_stock = False
    has_unknown_stock = False
    has_offline_offer = False
    offer_counts: list[int] = []

    for step in next_steps:
        eff_rate = float(step["effective_rate"])
        raw_rate = _positive_float(step.get("raw_rate")) or _positive_float(step.get("rate")) or eff_rate
        if step.get("stock_known") is False:
            has_unknown_stock = True
        if step.get("online") is False:
            has_offline_offer = True
        raw_avail = step.get("available_from")
        if raw_avail is not None:
            avail_num = _non_negative_float(raw_avail)
            if avail_num is None or avail_num <= 0:
                has_zero_stock = True
                max_start_candidates.append(0.0)
            else:
                max_start_candidates.append(avail_num / cum_in)
        min_from = _positive_float(step.get("min_trade_from"))
        if min_from is not None:
            min_start_candidates.append(min_from / cum_in)
        if step.get("offer_count") is not None:
            try:
                offer_counts.append(int(step["offer_count"]))
            except (TypeError, ValueError):
                pass
        cum_in *= eff_rate
        raw_cum *= raw_rate

    finish_amount = cum_in
    profit = finish_amount - 1.0
    margin = profit
    raw_margin = raw_cum - 1.0
    step_count = len(next_steps)

    min_start_amount = max(min_start_candidates) if min_start_candidates else 1.0
    max_start_amount = min(max_start_candidates) if max_start_candidates else 0.0
    min_offers = min(offer_counts) if offer_counts else None

    discrete = _simulate_discrete_cycle(next_steps) if not has_unknown_stock else None

    risk_flags: list[str] = []
    if has_unknown_stock:
        risk_flags.append("unknown_stock")
    if has_offline_offer:
        risk_flags.append("offline_offer")
    if has_zero_stock or (max_start_candidates and max_start_amount <= 0):
        risk_flags.append("no_stock")
    if any(step.get("lot_feasible") is False for step in next_steps):
        risk_flags.append("insufficient_stock")
    if any(bool(step.get("low_volume")) for step in next_steps):
        risk_flags.append("low_volume")
    if min_start_candidates and max_start_candidates and max_start_amount + 1e-9 < min_start_amount:
        risk_flags.append("below_min_lot")
    if discrete is not None:
        if not discrete["feasible"]:
            if "below_min_lot" not in risk_flags:
                risk_flags.append("below_min_lot")
        elif margin >= min_margin and discrete["profit"] <= 0:
            risk_flags.append("lot_mismatch")
    if min_offers is not None and min_offers < 2:
        risk_flags.append("thin_orderbook")
    if any(bool(step.get("price_outlier")) for step in next_steps):
        risk_flags.append("price_outlier")

    has_stock_data = bool(max_start_candidates) or has_unknown_stock
    executable = (
        not has_unknown_stock
        and not has_offline_offer
        and (not has_stock_data or (max_start_amount > 0 and max_start_amount + 1e-9 >= min_start_amount))
        and "no_stock" not in risk_flags
        and "insufficient_stock" not in risk_flags
        and "low_volume" not in risk_flags
        and "below_min_lot" not in risk_flags
        and "lot_mismatch" not in risk_flags
    )

    profitable = margin >= min_margin
    if not profitable:
        severity = "watch"
    elif executable and margin >= 0.02 and "price_outlier" not in risk_flags and "thin_orderbook" not in risk_flags:
        severity = "signal"
    elif executable:
        severity = "weak"
    else:
        severity = "watch"

    leftovers: list[dict[str, Any]] = []
    if discrete is not None and discrete["feasible"]:
        sample_start = float(discrete["start_amount"])
        sample_finish = float(discrete["finish_amount"])
        sample_profit = float(discrete["profit"])
        max_start_amount = float(discrete.get("max_feasible_start") or max_start_amount)
        min_start_amount = float(discrete.get("min_feasible_start") or min_start_amount)
        leftovers = list(discrete.get("leftovers") or [])
        enriched_steps: list[dict[str, Any]] = []
        for idx, step in enumerate(next_steps):
            step_copy = dict(step)
            run_step = discrete["steps"][idx] if idx < len(discrete["steps"]) else {}
            step_copy["sample_amount_in"] = float(run_step.get("amount_in") or 0.0)
            step_copy["sample_amount_out"] = float(run_step.get("amount_out") or 0.0)
            step_copy["lots"] = int(run_step.get("lots") or 0)
            step_copy["leftover_in"] = float(run_step.get("leftover_in") or 0.0)
            enriched_steps.append(step_copy)
        max_profit = sample_profit if (executable and sample_profit > 0) else 0.0
    else:
        sample_start = max_start_amount if (executable and max_start_amount > 0) else min_start_amount
        running = sample_start
        enriched_steps = []
        for step in next_steps:
            step_out = running * float(step["effective_rate"])
            step_copy = dict(step)
            step_copy["sample_amount_in"] = running
            step_copy["sample_amount_out"] = step_out
            enriched_steps.append(step_copy)
            running = step_out
        sample_finish = running
        sample_profit = sample_finish - sample_start
        max_profit = max_start_amount * margin if (executable and margin > 0 and max_start_amount > 0) else 0.0

    rank_score = margin / (step_count**0.75)
    if not executable:
        rank_score *= 0.25
    if "price_outlier" in risk_flags:
        rank_score *= 0.5
    if "thin_orderbook" in risk_flags:
        rank_score *= 0.75

    return {
        "route": full_route,
        "steps": enriched_steps,
        "step_count": step_count,
        "start_amount": 1.0,
        "finish_amount": finish_amount,
        "profit": profit,
        "margin": margin,
        "raw_margin": raw_margin,
        "rank_score": rank_score,
        "min_volume": max_start_amount,
        "min_start_amount": min_start_amount,
        "max_start_amount": max_start_amount,
        "max_profit": max_profit,
        "sample_start_amount": sample_start,
        "sample_finish_amount": sample_finish,
        "sample_profit": sample_profit,
        "leftovers": leftovers,
        "min_offers": min_offers,
        "executable": executable,
        "risk_flags": risk_flags,
        "profitable": profitable,
        "severity": severity,
    }


def _collect_cycles_from_edges(
    edges: list[dict[str, Any]],
    *,
    base: str,
    max_steps: int = MAX_CYCLE_STEPS,
    min_margin: float = DEFAULT_CYCLE_MIN_MARGIN,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    base = _clean_currency_id(base)
    max_steps = max(2, min(MAX_CYCLE_STEPS, int(max_steps or MAX_CYCLE_STEPS)))
    min_margin = max(0.0, float(min_margin or 0.0))
    graph: dict[str, list[dict[str, Any]]] = {}
    for edge in edges:
        source = _clean_currency_id(edge.get("from"))
        target = _clean_currency_id(edge.get("to"))
        rate = _positive_float(edge.get("effective_rate"))
        if not source or not target or source == target or rate is None:
            continue
        normalized = dict(edge)
        normalized["from"] = source
        normalized["to"] = target
        normalized["effective_rate"] = rate
        graph.setdefault(source, []).append(normalized)

    for outgoing in graph.values():
        outgoing.sort(key=lambda edge: edge["effective_rate"], reverse=True)

    profitable_cycles: list[dict[str, Any]] = []
    near_cycles: list[dict[str, Any]] = []
    seen_routes: set[tuple[str, ...]] = set()

    def walk(current: str, route: list[str], steps: list[dict[str, Any]], visited: set[str]) -> None:
        if len(steps) >= max_steps:
            return
        for edge in graph.get(current, []):
            next_currency = edge["to"]
            next_steps = [*steps, edge]
            if next_currency == base:
                if len(next_steps) < 2:
                    continue
                full_route = [*route, base]
                route_key = tuple(full_route)
                if route_key in seen_routes:
                    continue
                seen_routes.add(route_key)
                evaluated = _evaluate_cycle(full_route, next_steps, min_margin=min_margin)
                if evaluated["profitable"]:
                    profitable_cycles.append(evaluated)
                else:
                    near_cycles.append(evaluated)
                continue
            if next_currency in visited:
                continue
            walk(next_currency, [*route, next_currency], next_steps, {*visited, next_currency})

    if base:
        walk(base, [base], [], {base})

    profitable_cycles.sort(
        key=lambda item: (1 if item["executable"] else 0, item["rank_score"], item["margin"], -item["step_count"]),
        reverse=True,
    )
    near_cycles.sort(
        key=lambda item: (item["margin"], 1 if item["executable"] else 0, -item["step_count"]),
        reverse=True,
    )
    return profitable_cycles, near_cycles


def find_currency_cycles_from_edges(
    edges: list[dict[str, Any]],
    *,
    base: str,
    max_steps: int = MAX_CYCLE_STEPS,
    min_margin: float = DEFAULT_CYCLE_MIN_MARGIN,
    limit: int = DEFAULT_CYCLE_LIMIT,
) -> list[dict[str, Any]]:
    profitable_cycles, _ = _collect_cycles_from_edges(
        edges,
        base=base,
        max_steps=max_steps,
        min_margin=min_margin,
    )
    return profitable_cycles[: max(1, limit)]


def _summarize_edges(edges: list[dict[str, Any]]) -> list[dict[str, Any]]:
    summary: list[dict[str, Any]] = []
    for edge in edges:
        summary.append(
            {
                "from": edge.get("from"),
                "to": edge.get("to"),
                "rate": edge.get("rate"),
                "raw_rate": edge.get("raw_rate"),
                "effective_rate": edge.get("effective_rate"),
                "second_best_rate": edge.get("second_best_rate"),
                "available_from": edge.get("available_from"),
                "available_to": edge.get("available_to"),
                "min_trade_from": edge.get("min_trade_from"),
                "min_trade_to": edge.get("min_trade_to"),
                "stock": edge.get("stock"),
                "stock_known": bool(edge.get("stock_known", True)),
                "online": edge.get("online"),
                "offer_count": edge.get("offer_count") or 0,
                "low_volume": bool(edge.get("low_volume")),
                "lot_feasible": bool(edge.get("lot_feasible", True)),
                "price_outlier": bool(edge.get("price_outlier")),
            }
        )
    summary.sort(key=lambda item: (str(item.get("from") or ""), str(item.get("to") or "")))
    return summary


async def fetch_currency_cycle_edges(
    *,
    league: str,
    targets: list[str],
    status: str = "online",
    fee_pct: float = DEFAULT_CYCLE_FEE_PCT,
    min_volume: float = DEFAULT_CYCLE_MIN_VOLUME,
    pair_timeout_seconds: float = DEFAULT_PAIR_TIMEOUT_SECONDS,
    fetcher: ExchangeFetcher = get_exchange_offers_many,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    edges: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    pair_count = 0
    cooldown_retry_after: float | None = None

    for idx, have in enumerate(targets):
        wants = [want for want in targets if want != have]
        pair_count += len(wants)
        if not wants:
            continue
        if cooldown_retry_after is not None:
            for want in wants:
                errors.append(
                    {
                        "have": have,
                        "want": want,
                        "error": f"rate limited (Retry-After {int(round(cooldown_retry_after))}s)",
                        "rate_limited": True,
                        "retry_after": cooldown_retry_after,
                    }
                )
            continue
        try:
            payload = await asyncio.wait_for(
                fetcher(league=league, have=have, want=wants, status=status),
                timeout=max(1.0, pair_timeout_seconds),
            )
            for want in wants:
                edge = best_exchange_edge(payload, have=have, want=want, fee_pct=fee_pct, min_volume=min_volume)
                if edge:
                    edges.append(edge)
        except TimeoutError:
            for want in wants:
                errors.append({"have": have, "want": want, "error": "exchange pair timeout", "timeout": True})
        except Exception as exc:  # pragma: no cover - defensive around live API failures
            rate_limited = _is_rate_limit_error(exc)
            retry_after = _extract_retry_after_seconds(exc) if rate_limited else None
            for want in wants:
                errors.append(
                    {
                        "have": have,
                        "want": want,
                        "error": str(exc),
                        "rate_limited": rate_limited,
                        "retry_after": retry_after,
                    }
                )
            if rate_limited and retry_after and retry_after >= 15:
                cooldown_retry_after = retry_after
        if DEFAULT_RATE_LIMIT_DELAY > 0 and idx < len(targets) - 1 and cooldown_retry_after is None:
            await asyncio.sleep(DEFAULT_RATE_LIMIT_DELAY)
    return edges, errors, pair_count


async def load_currency_cycles(
    *,
    league: str,
    base: str = "exalted",
    targets: list[str] | None = None,
    status: str = "online",
    max_steps: int = MAX_CYCLE_STEPS,
    min_margin: float = DEFAULT_CYCLE_MIN_MARGIN,
    fee_pct: float = DEFAULT_CYCLE_FEE_PCT,
    min_volume: float = DEFAULT_CYCLE_MIN_VOLUME,
    limit: int = DEFAULT_CYCLE_LIMIT,
    near_limit: int = DEFAULT_NEAR_CYCLE_LIMIT,
    pair_timeout_seconds: float = DEFAULT_PAIR_TIMEOUT_SECONDS,
    fetcher: ExchangeFetcher = get_exchange_offers_many,
    use_cache: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    normalized_targets = normalize_cycle_targets(base, targets)
    base_id = _clean_currency_id(base)
    max_possible_steps = max(2, min(MAX_CYCLE_STEPS, len(normalized_targets)))
    effective_max_steps = max(2, min(max_possible_steps, int(max_steps or max_possible_steps)))
    min_margin = max(0.0, float(min_margin or 0.0))
    fee_pct = max(0.0, float(fee_pct or 0.0))
    min_volume = max(0.0, float(min_volume or 0.0))
    limit = max(1, int(limit or DEFAULT_CYCLE_LIMIT))
    near_limit = max(0, int(near_limit or 0))

    sorted_targets_key = ",".join(sorted(normalized_targets))
    edge_cache_key = SQLiteCacheManager.get_dict_key(
        "currency-cycle-edges",
        league,
        sorted_targets_key,
        status,
        min_volume,
    )

    cached_bundle = SQLiteCacheManager.get(edge_cache_key) if (use_cache and not force_refresh) else None
    if cached_bundle and isinstance(cached_bundle, dict) and isinstance(cached_bundle.get("edges"), list):
        raw_edges = cached_bundle["edges"]
        errors = list(cached_bundle.get("errors") or [])
        pair_count = int(cached_bundle.get("pair_count") or 0)
        created_ts = float(cached_bundle.get("created_ts") or time.time())
        cached_hit = True
    else:
        created_ts = time.time()
        raw_edges, errors, pair_count = await fetch_currency_cycle_edges(
            league=league,
            targets=normalized_targets,
            status=status,
            fee_pct=0.0,
            min_volume=min_volume,
            pair_timeout_seconds=pair_timeout_seconds,
            fetcher=fetcher,
        )
        cached_hit = False
        if use_cache and raw_edges:
            SQLiteCacheManager.set(
                edge_cache_key,
                {
                    "created_ts": created_ts,
                    "edges": raw_edges,
                    "errors": errors,
                    "pair_count": pair_count,
                },
                EDGE_CACHE_TTL_SECONDS,
            )

    edges = _apply_fee_to_edges(raw_edges, fee_pct)
    profitable_cycles, near_cycles = _collect_cycles_from_edges(
        edges,
        base=base_id,
        max_steps=effective_max_steps,
        min_margin=min_margin,
    )
    retry_after_values = [
        float(err["retry_after"])
        for err in errors
        if isinstance(err, dict) and _positive_float(err.get("retry_after")) is not None
    ]
    rate_limited = any(isinstance(err, dict) and err.get("rate_limited") for err in errors)
    failed_pairs = len(errors)

    return {
        "schema_version": "poe2-currency-cycles/v1",
        "created_ts": created_ts,
        "league": league,
        "base": base_id,
        "targets": normalized_targets,
        "status": status,
        "max_steps": effective_max_steps,
        "max_possible_steps": max_possible_steps,
        "min_margin": min_margin,
        "fee_pct": fee_pct,
        "min_volume": min_volume,
        "pair_count": pair_count,
        "edge_count": len(edges),
        "failed_pairs": failed_pairs,
        "rate_limited": rate_limited,
        "retry_after": max(retry_after_values) if retry_after_values else None,
        "cycles": profitable_cycles[:limit],
        "near_cycles": near_cycles[:near_limit] if near_limit else [],
        "edges": _summarize_edges(edges),
        "errors": errors,
        "source": "trade2/exchange",
        "cached": cached_hit,
    }
