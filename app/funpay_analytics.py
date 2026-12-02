from __future__ import annotations

import math
import statistics
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone, tzinfo
from typing import Any


WEEKDAY_COUNT = 7
WEEKEND_DAYS = {4, 5, 6}  # Пт, Сб, Вс
WORKWEEK_DAYS = {0, 1, 2, 3}  # Пн, Вт, Ср, Чт
MAX_SEGMENT_GAP_DAYS = 14
SHRINKAGE_PRIOR_DAYS = 3.0
MAX_DAILY_TREND_LOG_SLOPE = 0.08  # ограничение экстраполяции ~8%/день


def _positive_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _point_price(point: dict[str, Any]) -> float | None:
    for key in ("market_price", "online_reference_price", "trimmed_median", "median", "best"):
        price = _positive_float(point.get(key))
        if price is not None:
            return price
    return None


def _point_ts(point: dict[str, Any]) -> float | None:
    for key in ("hour_ts", "created_ts", "ts"):
        ts = _positive_float(point.get(key))
        if ts is not None:
            return ts
    return None


def _resolve_tz(tz: tzinfo | None = None) -> tzinfo:
    if tz is not None:
        return tz
    return datetime.now(timezone.utc).astimezone().tzinfo or timezone.utc


def _local_dt(ts: float, tz: tzinfo) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(tz)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def _shrink(value: float | None, count: int, prior: float = SHRINKAGE_PRIOR_DAYS) -> float | None:
    if value is None or count <= 0:
        return None
    return value * (count / (count + prior))


def _log_to_pct(log_val: float | None) -> float | None:
    if log_val is None or not math.isfinite(log_val):
        return None
    return (math.exp(log_val) - 1.0) * 100.0


def hourly_history(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse raw snapshot points into latest observation per UTC hour."""
    buckets: dict[int, dict[str, Any]] = {}
    for point in points:
        created_ts = _positive_float(point.get("created_ts") or point.get("hour_ts"))
        if created_ts is None:
            continue
        hour_ts = int(created_ts // 3600) * 3600
        current = buckets.get(hour_ts)
        if not current or created_ts >= float(current.get("created_ts") or 0):
            buckets[hour_ts] = {
                **point,
                "hour_ts": hour_ts,
                "hour_at": datetime.fromtimestamp(hour_ts, tz=timezone.utc).isoformat(),
            }
    return [buckets[key] for key in sorted(buckets)]


def daily_series(
    points: list[dict[str, Any]],
    *,
    tz: tzinfo | None = None,
) -> list[dict[str, Any]]:
    """Aggregate hourly points into one equal-weight observation per calendar day in a single timezone."""
    resolved_tz = _resolve_tz(tz)
    by_day: dict[date, list[tuple[float, float, int]]] = defaultdict(list)
    for point in points:
        ts = _point_ts(point)
        price = _point_price(point)
        if ts is None or price is None:
            continue
        dt = _local_dt(ts, resolved_tz)
        by_day[dt.date()].append((ts, price, dt.hour))

    days: list[dict[str, Any]] = []
    for day_date in sorted(by_day):
        entries = sorted(by_day[day_date], key=lambda item: item[0])
        prices = [price for _, price, _ in entries]
        day_median = statistics.median(prices)
        days.append(
            {
                "date": day_date.isoformat(),
                "day_obj": day_date,
                "weekday": day_date.weekday(),
                "ts": entries[len(entries) // 2][0],
                "price": day_median,
                "min_price": min(prices),
                "max_price": max(prices),
                "hours_count": len({hour for _, _, hour in entries}),
                "points_count": len(entries),
            }
        )
    return days


def _split_segments(days: list[dict[str, Any]], max_gap_days: int = MAX_SEGMENT_GAP_DAYS) -> list[list[dict[str, Any]]]:
    if not days:
        return []
    segments: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in days:
        if current and (item["day_obj"] - current[-1]["day_obj"]).days > max_gap_days:
            segments.append(current)
            current = []
        current.append(item)
    if current:
        segments.append(current)
    return segments


def _fit_log_linear(xs: list[float], ys: list[float]) -> tuple[float, float]:
    """Return (intercept, slope) for OLS fit y = intercept + slope * x."""
    n = len(xs)
    if n == 0:
        return 0.0, 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    denom = sum((x - mx) ** 2 for x in xs)
    if denom <= 1e-9:
        return my, 0.0
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / denom
    intercept = my - slope * mx
    return intercept, slope


def _detrend_segment(segment: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float | None]:
    """Attach log-trend value, log residual, and % residual to each day in a continuous segment (O(N))."""
    n = len(segment)
    if n == 0:
        return [], None
    span_hours = (float(segment[-1]["ts"]) - float(segment[0]["ts"])) / 3600.0
    if n == 1 or span_hours < 18.0:
        return [
            {**item, "trend_price": item["price"], "log_residual": None, "residual_pct": None}
            for item in segment
        ], None

    origin_ts = float(segment[0]["ts"])
    xs = [(float(item["ts"]) - origin_ts) / 86400.0 for item in segment]
    ys = [math.log(item["price"]) for item in segment]

    if n <= 10:
        intercept, slope = _fit_log_linear(xs, ys)
        result = []
        for item, x, y in zip(segment, xs, ys):
            trend_log = intercept + slope * x
            log_res = y - trend_log
            result.append(
                {
                    **item,
                    "trend_price": math.exp(trend_log),
                    "log_residual": log_res,
                    "residual_pct": _log_to_pct(log_res),
                }
            )
        return result, slope

    # Двухуказательное скользящее окно ±7 дней: O(N) для длинных рядов.
    result = []
    left = 0
    right = 0
    recent_slope = 0.0
    for idx in range(n):
        x_center = xs[idx]
        while left < n and xs[left] < x_center - 7.0:
            left += 1
        while right < n and xs[right] <= x_center + 7.0:
            right += 1
        lo, hi = left, right
        if hi - lo < 4:
            lo = max(0, idx - 3)
            hi = min(n, idx + 4)
        intercept, slope = _fit_log_linear(xs[lo:hi], ys[lo:hi])
        trend_log = intercept + slope * x_center
        log_res = ys[idx] - trend_log
        recent_slope = slope
        result.append(
            {
                **item_at(segment, idx),
                "trend_price": math.exp(trend_log),
                "log_residual": log_res,
                "residual_pct": _log_to_pct(log_res),
            }
        )
    return result, recent_slope


def item_at(segment: list[dict[str, Any]], idx: int) -> dict[str, Any]:
    return segment[idx]


def _detrend_days_list(days: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float | None, int, int]:
    segments = _split_segments(days)
    detrended: list[dict[str, Any]] = []
    latest_slope: float | None = None
    latest_segment_days = 0
    for seg in segments:
        seg_days, seg_slope = _detrend_segment(seg)
        detrended.extend(seg_days)
        latest_slope = seg_slope
        latest_segment_days = len(seg) if seg_slope is not None else 0
    return detrended, latest_slope, latest_segment_days, len(segments)


def _intraday_residuals(
    points: list[dict[str, Any]],
    *,
    tz: tzinfo,
) -> list[dict[str, Any]]:
    """Compute within-day log & % deviation from each calendar day's median price."""
    by_day: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for point in points:
        ts = _point_ts(point)
        price = _point_price(point)
        if ts is None or price is None:
            continue
        dt = _local_dt(ts, tz)
        by_day[dt.date()].append(
            {
                "created_ts": ts,
                "date": dt.date().isoformat(),
                "weekday": dt.weekday(),
                "hour": dt.hour,
                "price": price,
            }
        )

    items: list[dict[str, Any]] = []
    for day_date in sorted(by_day):
        day_entries = by_day[day_date]
        distinct_hours = {entry["hour"] for entry in day_entries}
        day_median = statistics.median([entry["price"] for entry in day_entries])
        for entry in day_entries:
            rel_pct = (
                ((entry["price"] / day_median) - 1.0) * 100.0
                if len(distinct_hours) >= 3 and day_median > 0
                else None
            )
            items.append({**entry, "intraday_rel_pct": rel_pct})
    return items


def _weekday_summary_from_days(detrended_days: list[dict[str, Any]]) -> list[dict[str, Any]]:
    buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for day in detrended_days:
        buckets[int(day["weekday"])].append(day)

    summary: list[dict[str, Any]] = []
    for weekday in range(WEEKDAY_COUNT):
        entries = buckets.get(weekday, [])
        log_res = [float(item["log_residual"]) for item in entries if item.get("log_residual") is not None]
        prices = [float(item["price"]) for item in entries if item.get("price") is not None]
        med_log = _median(log_res)
        mean_log = _mean(log_res)
        shrunk_log = _shrink(med_log, len(log_res)) if med_log is not None else None
        med_pct = _log_to_pct(med_log)
        mean_pct = _log_to_pct(mean_log)
        shrunk_pct = _log_to_pct(shrunk_log)
        summary.append(
            {
                "weekday": weekday,
                "days": len(entries),
                "detrended_days": len(log_res),
                "hours": sum(int(item.get("hours_count") or 0) for item in entries),
                "avg_price": _mean(prices),
                "median_residual_pct": round(med_pct, 2) if med_pct is not None else None,
                "mean_residual_pct": round(mean_pct, 2) if mean_pct is not None else None,
                "shrunk_residual_pct": round(shrunk_pct, 2) if shrunk_pct is not None else None,
                "_shrunk_log_residual": shrunk_log,
            }
        )
    return summary


def _public_weekday_stats(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in row.items() if not k.startswith("_")} for row in rows]


def _weekend_effect_from_days(
    detrended_days: list[dict[str, Any]],
    *,
    unpaired_days: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compare Fri-Sun vs Mon-Thu detrended log-residuals by unique calendar ISO weeks.

    Все контрасты и усадка считаются в логарифмической шкале (log ratio уровней),
    чтобы прямой (будни -> выходные) и обратный (выходные -> будни) переходы были
    мультипликативно согласованы. Для непарных счётчиков дней и медиан при кросс-лиговой
    сводке используется `unpaired_days` (уникальные календарные даты, 1 дата = 1 голос).
    """
    by_league_week: dict[tuple[str, int, int], dict[str, list[float]]] = defaultdict(
        lambda: {"workweek": [], "weekend": []}
    )

    for day in detrended_days:
        log_res = day.get("log_residual")
        if log_res is None:
            continue
        log_val = float(log_res)
        iso_year, iso_week, _ = day["day_obj"].isocalendar()
        league_tag = str(day.get("league_key") or "primary")
        bucket = by_league_week[(league_tag, iso_year, iso_week)]
        if int(day["weekday"]) in WEEKEND_DAYS:
            bucket["weekend"].append(log_val)
        else:
            bucket["workweek"].append(log_val)

    unpaired_source = detrended_days if unpaired_days is None else unpaired_days
    workweek_all: list[float] = []
    weekend_all: list[float] = []
    for day in unpaired_source:
        log_res = day.get("log_residual")
        if log_res is None:
            continue
        if int(day["weekday"]) in WEEKEND_DAYS:
            weekend_all.append(float(log_res))
        else:
            workweek_all.append(float(log_res))

    by_calendar_week: dict[tuple[int, int], list[float]] = defaultdict(list)
    paired_league_weeks = 0
    for (_, iso_year, iso_week), bucket in by_league_week.items():
        if bucket["workweek"] and bucket["weekend"]:
            # Логарифм отношения уровня Пт–Вс к уровню Пн–Чт внутри одной недели
            log_contrast = (_mean(bucket["weekend"]) or 0.0) - (_mean(bucket["workweek"]) or 0.0)
            by_calendar_week[(iso_year, iso_week)].append(log_contrast)
            paired_league_weeks += 1

    paired_log_contrasts = [
        statistics.median(values)
        for _, values in sorted(by_calendar_week.items())
        if values
    ]

    paired_count = len(paired_log_contrasts)
    paired_med_log = _median(paired_log_contrasts)
    shrunk_log = _shrink(paired_med_log, paired_count, prior=2.0) if paired_med_log is not None else None
    positive_weeks = sum(1 for value in paired_log_contrasts if value > 0)
    negative_weeks = sum(1 for value in paired_log_contrasts if value < 0)

    paired_pct = _log_to_pct(paired_med_log)
    shrunk_pct = _log_to_pct(shrunk_log)

    workweek_med_log = _median(workweek_all)
    weekend_med_log = _median(weekend_all)
    unpaired_log_diff = (
        weekend_med_log - workweek_med_log
        if weekend_med_log is not None and workweek_med_log is not None
        else None
    )
    workweek_pct = _log_to_pct(workweek_med_log)
    weekend_pct = _log_to_pct(weekend_med_log)
    unpaired_pct = _log_to_pct(unpaired_log_diff)

    consistency = (
        max(positive_weeks, negative_weeks) / paired_count
        if paired_count > 0
        else 0.0
    )

    if paired_count < 2:
        bias = "insufficient_data"
        confidence = "low"
    else:
        effective = shrunk_pct if shrunk_pct is not None else 0.0
        if effective >= 1.5:
            bias = "weekend_higher"
        elif effective <= -1.5:
            bias = "weekend_lower"
        else:
            bias = "neutral"
        if paired_count >= 6 and consistency >= 0.65:
            confidence = "high"
        elif paired_count >= 3:
            confidence = "medium"
        else:
            confidence = "low"

    return {
        "bias": bias,
        "confidence": confidence,
        "paired_weeks": paired_count,
        "paired_league_weeks": paired_league_weeks,
        "positive_weeks": positive_weeks,
        "negative_weeks": negative_weeks,
        "paired_contrast_pct": round(paired_pct, 2) if paired_pct is not None else None,
        "shrunk_contrast_pct": round(shrunk_pct, 2) if shrunk_pct is not None else None,
        "workweek_days": len(workweek_all),
        "weekend_days": len(weekend_all),
        "workweek_median_pct": round(workweek_pct, 2) if workweek_pct is not None else None,
        "weekend_median_pct": round(weekend_pct, 2) if weekend_pct is not None else None,
        "unpaired_diff_pct": round(unpaired_pct, 2) if unpaired_pct is not None else None,
        "_shrunk_log_contrast": shrunk_log,
    }


def _public_weekend_effect(effect: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in effect.items() if not k.startswith("_")}


def _daily_volatility_pct(days: list[dict[str, Any]], hourly_points: list[dict[str, Any]]) -> float | None:
    daily_log_returns: list[float] = []
    for prev, curr in zip(days, days[1:]):
        gap = (curr["day_obj"] - prev["day_obj"]).days
        if 1 <= gap <= 3 and prev["price"] > 0 and curr["price"] > 0:
            daily_log_returns.append(math.log(curr["price"] / prev["price"]) / math.sqrt(gap))
    if len(daily_log_returns) >= 2:
        vol_pct = _log_to_pct(statistics.pstdev(daily_log_returns))
        return round(vol_pct, 2) if vol_pct is not None else None

    # Запасная оценка внутридневной волатильности с нормировкой на фактическую длительность интервала.
    per_hour_log_rets: list[float] = []
    for prev, curr in zip(hourly_points, hourly_points[1:]):
        p0, p1 = _point_price(prev), _point_price(curr)
        t0, t1 = _point_ts(prev), _point_ts(curr)
        if p0 and p1 and t0 and t1:
            dt_hours = (t1 - t0) / 3600.0
            if 0.5 <= dt_hours <= 4.0:
                per_hour_log_rets.append(math.log(p1 / p0) / math.sqrt(dt_hours))
    if len(per_hour_log_rets) >= 3:
        daily_log_vol = statistics.pstdev(per_hour_log_rets) * math.sqrt(24.0)
        vol_pct = _log_to_pct(min(0.35, daily_log_vol))
        return round(vol_pct, 2) if vol_pct is not None else None
    return None


def _target_window_info(reference_dt: datetime) -> dict[str, Any]:
    """Identify the next end-of-week (Fri-Sun) or workweek (Mon-Thu) target horizon."""
    wd = reference_dt.weekday()
    if wd in WORKWEEK_DAYS:
        days_to_sat = max(1, 5 - wd)
        target_day = reference_dt.date() + timedelta(days=days_to_sat)
        return {
            "target_kind": "end_of_week",
            "target_weekdays": [4, 5, 6],
            "horizon_days": days_to_sat,
            "target_date_obj": target_day,
            "target_date": target_day.isoformat(),
        }
    days_to_tue = (1 - wd) % 7 or 7
    target_day = reference_dt.date() + timedelta(days=days_to_tue)
    return {
        "target_kind": "next_workweek",
        "target_weekdays": [0, 1, 2, 3],
        "horizon_days": days_to_tue,
        "target_date_obj": target_day,
        "target_date": target_day.isoformat(),
    }


def _forecast_components(
    *,
    latest_slope: float | None,
    latest_segment_days: int,
    weekend_effect: dict[str, Any],
    target_kind: str,
    horizon_days: int,
    beats_flat: bool,
) -> tuple[float | None, float | None, float | None]:
    """Единая мультипликативная модель прогноза (тренд × сезонность в лог-шкале) для расчёта и бэктеста."""
    if latest_slope is None or latest_segment_days < 2:
        return None, None, None
    clamped_slope = max(-MAX_DAILY_TREND_LOG_SLOPE, min(MAX_DAILY_TREND_LOG_SLOPE, latest_slope))
    base_damp = 0.55 if beats_flat else 0.35
    damp = min(1.0, latest_segment_days / 7.0) * base_damp
    trend_log = clamped_slope * horizon_days * damp

    shrunk_log = weekend_effect.get("_shrunk_log_contrast")
    if int(weekend_effect.get("paired_weeks") or 0) >= 2 and shrunk_log is not None:
        seasonal_log = float(shrunk_log) if target_kind == "end_of_week" else -float(shrunk_log)
    else:
        seasonal_log = 0.0

    total_log = trend_log + seasonal_log
    return _log_to_pct(trend_log), _log_to_pct(seasonal_log), _log_to_pct(total_log)


def _walk_forward_backtest(days: list[dict[str, Any]], *, tz: tzinfo) -> dict[str, Any]:
    """Walk-forward оценка той же модели прогноза на неперекрывающихся целевых горизонтах."""
    n = len(days)
    if n < 5:
        return {
            "samples": 0,
            "flat_mae_pct": None,
            "model_mae_pct": None,
            "beats_flat": False,
        }

    flat_errors: list[float] = []
    model_errors: list[float] = []
    idx = 2
    while idx < n:
        anchor = days[idx]
        anchor_dt = _local_dt(float(anchor["ts"]), tz)
        target_info = _target_window_info(anchor_dt)
        target_day_obj = target_info["target_date_obj"]
        target_weekdays = set(target_info["target_weekdays"])

        # Ищем фактическое наблюдение строго на заявленную целевую дату (без подмены горизонта)
        target_idx = None
        for probe in range(idx + 1, n):
            probe_day = days[probe]["day_obj"]
            if probe_day == target_day_obj:
                target_idx = probe
                break
            if probe_day > target_day_obj:
                break
        if target_idx is None:
            idx += 1
            continue

        # Используем строго прошлые наблюдения <= idx без утечки будущего
        past_days = days[: idx + 1]
        past_detrended, past_slope, past_seg_days, _ = _detrend_days_list(past_days)
        past_wknd = _weekend_effect_from_days(past_detrended)

        prior_count = len(flat_errors)
        prior_flat = _mean(flat_errors)
        prior_model = _mean(model_errors)
        prior_beats = bool(
            prior_count >= 4
            and prior_flat is not None
            and prior_model is not None
            and prior_flat > 0
            and prior_model <= prior_flat * 0.9
        )

        _, _, pred_pct = _forecast_components(
            latest_slope=past_slope,
            latest_segment_days=past_seg_days,
            weekend_effect=past_wknd,
            target_kind=str(target_info["target_kind"]),
            horizon_days=int(target_info["horizon_days"]),
            beats_flat=prior_beats,
        )
        if pred_pct is None:
            idx += 1
            continue

        actual_pct = (days[target_idx]["price"] / anchor["price"] - 1.0) * 100.0
        flat_errors.append(abs(actual_pct))
        model_errors.append(abs(actual_pct - pred_pct))
        idx = target_idx

    samples = len(flat_errors)
    flat_mae = _mean(flat_errors)
    model_mae = _mean(model_errors)
    beats_flat = bool(
        samples >= 4
        and flat_mae is not None
        and model_mae is not None
        and flat_mae > 0
        and model_mae <= flat_mae * 0.9
    )
    return {
        "samples": samples,
        "flat_mae_pct": round(flat_mae, 2) if flat_mae is not None else None,
        "model_mae_pct": round(model_mae, 2) if model_mae is not None else None,
        "beats_flat": beats_flat,
    }


def _merge_hour_intervals(hours: set[int]) -> list[tuple[int, int]]:
    if not hours:
        return []
    sorted_hours = sorted(hours)
    intervals: list[tuple[int, int]] = []
    start = previous = sorted_hours[0]
    for hour in sorted_hours[1:]:
        if hour == previous + 1:
            previous = hour
            continue
        intervals.append((start, previous + 1))
        start = previous = hour
    intervals.append((start, previous + 1))
    return intervals


def _hour_intervals(items: list[dict[str, Any]], *, prefer: str) -> list[dict[str, Any]]:
    buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        buckets[int(item["hour"])].append(item)
    if not buckets:
        return []

    raw_scores = []
    for hour, entries in buckets.items():
        prices = [float(entry["price"]) for entry in entries]
        rels = [float(entry["intraday_rel_pct"]) for entry in entries if entry.get("intraday_rel_pct") is not None]
        raw_scores.append(
            {
                "hour": hour,
                "avg_price": _mean(prices),
                "rel_pct": _median(rels) if rels else None,
                "points": len(prices),
            }
        )

    # Строго одна шкала для всего рейтинга часов (не смешиваем % и ₽):
    # используем внутридневные остатки только если ими покрыты все часы-кандидаты,
    # иначе ранжируем все часы единообразно по цене, не теряя редкие часы.
    detrended_scores = [row for row in raw_scores if row["rel_pct"] is not None]
    use_rel = len(detrended_scores) == len(raw_scores) and len(detrended_scores) >= 2
    scores = detrended_scores if use_rel else raw_scores

    reverse = prefer == "high"
    scores.sort(
        key=lambda item: (item["rel_pct"] if use_rel else (item["avg_price"] or 0.0)),
        reverse=reverse,
    )
    min_hours = 2 if len(scores) >= 2 else 1
    take = min(6, max(min_hours, math.ceil(len(scores) * 0.25)))
    selected = {int(item["hour"]) for item in scores[:take]}

    intervals = []
    for start_hour, end_hour in _merge_hour_intervals(selected):
        interval_items = [item for item in items if start_hour <= int(item["hour"]) < end_hour]
        prices = [float(item["price"]) for item in interval_items]
        rels = [float(item["intraday_rel_pct"]) for item in interval_items if item.get("intraday_rel_pct") is not None]
        med_rel = _median(rels) if rels else None
        intervals.append(
            {
                "start_hour": start_hour,
                "end_hour": end_hour,
                "avg_price": _mean(prices),
                "rel_to_day_pct": round(med_rel, 2) if med_rel is not None else None,
                "points": len(prices),
            }
        )
    intervals.sort(
        key=lambda item: (
            item["rel_to_day_pct"]
            if (use_rel and item.get("rel_to_day_pct") is not None)
            else (item["avg_price"] or 0.0)
        ),
        reverse=reverse,
    )
    return intervals[:2]


def _calendar_recommendation(
    items: list[dict[str, Any]],
    weekday_stats: list[dict[str, Any]],
    *,
    prefer: str,
) -> dict[str, Any] | None:
    day_buckets: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        day_buckets[int(item["weekday"])].append(item)

    stats_by_wd = {int(row["weekday"]): row for row in weekday_stats}
    all_candidates = []
    for wd, entries in day_buckets.items():
        prices = [float(entry["price"]) for entry in entries if entry.get("price") is not None]
        if not prices:
            continue
        wd_stat = stats_by_wd.get(wd) or {}
        rel = wd_stat.get("shrunk_residual_pct")
        med_rel = wd_stat.get("median_residual_pct")
        avg_price = _mean(prices)
        all_candidates.append(
            {
                "weekday": wd,
                "avg_price": avg_price,
                "min_price": min(prices),
                "max_price": max(prices),
                "points": len(prices),
                "days": int(wd_stat.get("days") or len({entry["date"] for entry in entries})),
                "rel_to_trend_pct": rel,
                "median_residual_pct": med_rel,
            }
        )
    if not all_candidates:
        return None

    # Строго одна шкала: детрендированный рейтинг используется, только если им покрыты
    # все наблюдаемые дни недели (>=2), иначе все кандидаты ранжируются единообразно по цене.
    detrended_candidates = [c for c in all_candidates if c["rel_to_trend_pct"] is not None]
    use_detrended = len(detrended_candidates) == len(all_candidates) and len(detrended_candidates) >= 2
    pool = detrended_candidates if use_detrended else all_candidates
    basis = "detrended" if use_detrended else "raw_price"

    reverse = prefer == "high"
    pool.sort(
        key=lambda item: (
            item["rel_to_trend_pct"] if use_detrended else (item["avg_price"] or 0.0),
            item["avg_price"] or 0.0,
        ),
        reverse=reverse,
    )
    selected_day = {**pool[0], "basis": basis}
    day_items = day_buckets.get(int(selected_day["weekday"]), [])
    hour_source = "weekday"
    if len({item["hour"] for item in day_items}) < 2:
        day_items = items
        hour_source = "all_days"
    return {
        **selected_day,
        "hour_intervals": _hour_intervals(day_items, prefer=prefer),
        "hour_source": hour_source,
    }


def build_funpay_calendar_recommendations(
    hourly_points: list[dict[str, Any]],
    *,
    tz: tzinfo | None = None,
) -> dict[str, Any]:
    """Detrended weekday + intraday buy/sell windows with honest repetition-based confidence."""
    resolved_tz = _resolve_tz(tz)
    items = _intraday_residuals(hourly_points, tz=resolved_tz)
    days = daily_series(hourly_points, tz=resolved_tz)
    detrended_days, _, _, _ = _detrend_days_list(days)
    weekday_stats = _weekday_summary_from_days(detrended_days)

    buy = _calendar_recommendation(items, weekday_stats, prefer="low")
    sell = _calendar_recommendation(items, weekday_stats, prefer="high")

    sample_days = len(days)
    weekday_count = len({day["weekday"] for day in days})
    min_rec_days = min(
        int((buy or {}).get("days") or 0),
        int((sell or {}).get("days") or 0),
    )
    has_weekday_hours = (
        (buy or {}).get("hour_source") == "weekday"
        and (sell or {}).get("hour_source") == "weekday"
    )

    if len(items) < 24 or weekday_count < 3:
        confidence = "insufficient"
    elif len(items) >= 72 and weekday_count == 7 and min_rec_days >= 2 and has_weekday_hours:
        confidence = "ok"
    else:
        confidence = "partial"

    detrended_wd_count = sum(1 for row in weekday_stats if row.get("shrunk_residual_pct") is not None)
    return {
        "timezone": _local_dt(time.time(), resolved_tz).tzname(),
        "sample_hours": len(items),
        "sample_days": sample_days,
        "weekday_count": weekday_count,
        "confidence": confidence,
        "basis": "detrended" if detrended_wd_count >= 2 else "raw_price",
        "buy": buy,
        "sell": sell,
    }


def build_cross_league_seasonality(
    series_by_league: dict[str, list[dict[str, Any]]],
    *,
    tz: tzinfo | None = None,
) -> dict[str, Any]:
    """Pool dimensionless detrended log-residuals across FunPay leagues with 1 vote per calendar date."""
    resolved_tz = _resolve_tz(tz)
    pooled_league_days: list[dict[str, Any]] = []
    by_date_logs: dict[date, list[float]] = defaultdict(list)
    by_date_hours: dict[date, int] = defaultdict(int)
    leagues_used: list[str] = []

    for league_key, raw_points in sorted(series_by_league.items()):
        h_points = hourly_history(raw_points)
        d_points = daily_series(h_points, tz=resolved_tz)
        if len(d_points) < 2:
            continue
        league_had_detrended = False
        for seg in _split_segments(d_points):
            seg_days, seg_slope = _detrend_segment(seg)
            if seg_slope is None:
                continue
            for item in seg_days:
                if item.get("log_residual") is not None:
                    pooled_league_days.append({**item, "league_key": league_key})
                    by_date_logs[item["day_obj"]].append(float(item["log_residual"]))
                    by_date_hours[item["day_obj"]] += int(item.get("hours_count") or 0)
                    league_had_detrended = True
        if league_had_detrended:
            leagues_used.append(league_key)

    # Объединяем остатки сначала по уникальной календарной дате (1 дата = 1 голос в статистике дней недели).
    unique_date_days: list[dict[str, Any]] = []
    for day_obj in sorted(by_date_logs):
        med_log = statistics.median(by_date_logs[day_obj])
        unique_date_days.append(
            {
                "date": day_obj.isoformat(),
                "day_obj": day_obj,
                "weekday": day_obj.weekday(),
                "price": None,
                "hours_count": by_date_hours[day_obj],
                "log_residual": med_log,
                "residual_pct": _log_to_pct(med_log),
            }
        )

    weekday_stats = _weekday_summary_from_days(unique_date_days)
    weekend_effect = _weekend_effect_from_days(pooled_league_days, unpaired_days=unique_date_days)
    return {
        "timezone": _local_dt(time.time(), resolved_tz).tzname(),
        "leagues_used": leagues_used,
        "league_count": len(leagues_used),
        "league_days": len(pooled_league_days),
        "unique_dates": len(unique_date_days),
        "weekday_count": sum(1 for row in weekday_stats if row["detrended_days"] > 0),
        "weekdays": _public_weekday_stats(weekday_stats),
        "weekend_effect": _public_weekend_effect(weekend_effect),
    }


def build_funpay_dynamics_analytics(
    league_points: list[dict[str, Any]],
    *,
    current_price: float | None = None,
    cross_league_series: dict[str, list[dict[str, Any]]] | None = None,
    in_game_reference: dict[str, Any] | None = None,
    tz: tzinfo | None = None,
) -> dict[str, Any]:
    """Build detrended trend, weekday/weekend seasonality, and cautious short-horizon forecast."""
    resolved_tz = _resolve_tz(tz)
    h_points = hourly_history(league_points)
    d_points = daily_series(h_points, tz=resolved_tz)

    detrended_days, latest_slope, latest_segment_days, segment_count = _detrend_days_list(d_points)

    if current_price is None and h_points:
        current_price = _point_price(h_points[-1])

    observed_days = len(d_points)
    date_span_days = (
        (d_points[-1]["day_obj"] - d_points[0]["day_obj"]).days + 1
        if observed_days >= 2
        else observed_days
    )
    missing_days = max(0, date_span_days - observed_days)

    slope_pct_per_day = (
        round(_log_to_pct(latest_slope) or 0.0, 2)
        if latest_slope is not None and latest_segment_days >= 2
        else None
    )
    slope_pct_per_week = (
        round(_log_to_pct(latest_slope * 7.0) or 0.0, 2)
        if latest_slope is not None and latest_segment_days >= 2
        else None
    )

    if slope_pct_per_day is None:
        trend_direction = "unknown"
    elif slope_pct_per_day >= 1.0 or (slope_pct_per_week is not None and slope_pct_per_week >= 3.0):
        trend_direction = "up"
    elif slope_pct_per_day <= -1.0 or (slope_pct_per_week is not None and slope_pct_per_week <= -3.0):
        trend_direction = "down"
    else:
        trend_direction = "flat"

    last_detrended = detrended_days[-1] if detrended_days else None
    deviation_from_trend_pct = (
        round(float(last_detrended["residual_pct"]), 2)
        if last_detrended and last_detrended.get("residual_pct") is not None
        else None
    )

    volatility_pct = _daily_volatility_pct(d_points, h_points)
    weekday_stats = _weekday_summary_from_days(detrended_days)
    weekend_effect = _weekend_effect_from_days(detrended_days)
    backtest = _walk_forward_backtest(d_points, tz=resolved_tz)

    ref_ts = _point_ts(h_points[-1]) if h_points else time.time()
    ref_dt = _local_dt(ref_ts or time.time(), resolved_tz)
    target_info = _target_window_info(ref_dt)
    horizon_days = int(target_info["horizon_days"])

    trend_component_pct: float | None = None
    seasonal_component_pct: float | None = None
    projected_change_pct: float | None = None
    projected_price: float | None = None
    range_low: float | None = None
    range_high: float | None = None

    if current_price is not None:
        t_pct, s_pct, total_pct = _forecast_components(
            latest_slope=latest_slope,
            latest_segment_days=latest_segment_days,
            weekend_effect=weekend_effect,
            target_kind=str(target_info["target_kind"]),
            horizon_days=horizon_days,
            beats_flat=bool(backtest["beats_flat"]),
        )
        if total_pct is not None:
            trend_component_pct = round(t_pct or 0.0, 2)
            seasonal_component_pct = round(s_pct or 0.0, 2)
            projected_change_pct = round(total_pct, 2)
            projected_price = round(current_price * (1.0 + projected_change_pct / 100.0), 4)
            band_pct = max(3.5, min(35.0, (volatility_pct or 5.0) * math.sqrt(horizon_days)))
            range_low = round(max(0.0001, projected_price * (1.0 - band_pct / 100.0)), 4)
            range_high = round(projected_price * (1.0 + band_pct / 100.0), 4)

    # Уверенность ограничена актуальным покрытием последнего непрерывного сегмента
    # (старый сегмент до >14-дневного разрыва не может дать высокую уверенность новому прогнозу).
    if observed_days < 3 or latest_segment_days < 2 or current_price is None or projected_price is None:
        forecast_status = "insufficient_data"
        forecast_confidence = "low"
    elif latest_segment_days < 7 or weekend_effect["paired_weeks"] < 2:
        forecast_status = "early"
        forecast_confidence = "low"
    elif latest_segment_days >= 14 and weekend_effect["paired_weeks"] >= 6 and backtest["beats_flat"]:
        forecast_status = "ok"
        forecast_confidence = "high"
    else:
        forecast_status = "ok"
        forecast_confidence = "medium"

    if forecast_status == "insufficient_data" or projected_change_pct is None:
        forecast_direction = "insufficient_data"
    elif projected_change_pct >= 2.0:
        forecast_direction = "up"
    elif projected_change_pct <= -2.0:
        forecast_direction = "down"
    else:
        forecast_direction = "flat"

    cross_league_ref = (
        build_cross_league_seasonality(cross_league_series, tz=resolved_tz)
        if cross_league_series
        else None
    )

    daily_public = [
        {
            "date": item["date"],
            "weekday": item["weekday"],
            "ts": item["ts"],
            "price": round(item["price"], 4),
            "min_price": round(item["min_price"], 4),
            "max_price": round(item["max_price"], 4),
            "trend_price": round(item["trend_price"], 4) if item.get("trend_price") is not None else None,
            "residual_pct": round(item["residual_pct"], 2) if item.get("residual_pct") is not None else None,
            "hours_count": item["hours_count"],
        }
        for item in detrended_days
    ]

    return {
        "timezone": _local_dt(time.time(), resolved_tz).tzname(),
        "coverage": {
            "observed_days": observed_days,
            "observed_hours": len(h_points),
            "date_span_days": date_span_days,
            "missing_days": missing_days,
            "weekday_count": sum(1 for row in weekday_stats if row["days"] > 0),
            "segments": segment_count,
            "latest_segment_days": latest_segment_days,
            "first_date": d_points[0]["date"] if d_points else None,
            "last_date": d_points[-1]["date"] if d_points else None,
        },
        "trend": {
            "direction": trend_direction,
            "slope_pct_per_day": slope_pct_per_day,
            "slope_pct_per_week": slope_pct_per_week,
            "deviation_from_trend_pct": deviation_from_trend_pct,
            "daily_volatility_pct": volatility_pct,
        },
        "weekdays": _public_weekday_stats(weekday_stats),
        "weekend_effect": _public_weekend_effect(weekend_effect),
        "forecast": {
            "status": forecast_status,
            "confidence": forecast_confidence,
            "direction": forecast_direction,
            "target_kind": target_info["target_kind"],
            "target_date": target_info["target_date"],
            "horizon_days": horizon_days,
            "current_price": round(current_price, 4) if current_price is not None else None,
            "projected_price": projected_price,
            "projected_change_pct": projected_change_pct,
            "trend_component_pct": trend_component_pct,
            "seasonal_component_pct": seasonal_component_pct,
            "range_low": range_low,
            "range_high": range_high,
            "backtest": backtest,
        },
        "daily_series": daily_public[-90:],
        "cross_league_reference": cross_league_ref,
        "in_game_reference": in_game_reference,
    }
