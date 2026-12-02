from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import uvicorn

from app.ai_context import load_ai_market_context
from app.collector.discover import run_discovery, save_source_map
from app.collector.sync import sync_all, sync_pair
from app.codex_market_analyzer import run_codex_market_analysis
from app.currency_cycles import load_currency_cycles
from app.currency_analyzer import load_currency_trend_context
from app.db.migrate import migrate
from app.db.session import get_session
from app.funpay_market import (
    backfill_funpay_rub_aggregates,
    collect_funpay_rub_market_snapshot,
    compact_funpay_rub_offers,
    run_funpay_rub_snapshot_loop,
)
from app.history_compaction import compact_market_history
from app.item_parser import parse_item_text
from app.market_snapshots import (
    DEFAULT_MARKET_CURRENCY_TARGETS,
    collect_market_snapshots,
    parse_league_start,
    run_market_snapshot_loop,
    split_csv,
)
from app.notification_worker import process_due_telegram_notifications
from app.trade2 import get_pasted_item_market


def run_web():
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app.web.main:app", host="0.0.0.0", port=port, reload=False)


def main():
    parser = argparse.ArgumentParser(description="poe2 ninja economy collector")
    sub = parser.add_subparsers(dest="command")

    discover_cmd = sub.add_parser("discover")
    discover_cmd.add_argument("--league", required=True)
    discover_cmd.add_argument("--category", required=True)

    sync_cmd = sub.add_parser("sync")
    sync_cmd.add_argument("--league")
    sync_cmd.add_argument("--category")
    sync_cmd.add_argument("--all", action="store_true")

    ai_context_cmd = sub.add_parser("ai-context")
    ai_context_cmd.add_argument("--league", required=True)
    ai_context_cmd.add_argument("--category", required=True)
    ai_context_cmd.add_argument("--target", default="exalted")
    ai_context_cmd.add_argument("--status", choices=("online", "any"), default="any")
    ai_context_cmd.add_argument("--league-day", type=int)
    ai_context_cmd.add_argument("--limit", type=int, default=80)
    ai_context_cmd.add_argument("--refresh", action="store_true")

    market_analyze_cmd = sub.add_parser("market-analyze")
    market_analyze_cmd.add_argument("--league", required=True)
    market_analyze_cmd.add_argument("--category", required=True)
    market_analyze_cmd.add_argument("--target", default="exalted")
    market_analyze_cmd.add_argument("--status", choices=("online", "any"), default="any")
    market_analyze_cmd.add_argument("--league-day", type=int)
    market_analyze_cmd.add_argument("--limit", type=int, default=80)
    market_analyze_cmd.add_argument("--max-candidates", type=int, default=10)
    market_analyze_cmd.add_argument("--refresh", action="store_true")
    market_analyze_cmd.add_argument("--codex-bin", default="codex")
    market_analyze_cmd.add_argument("--model")
    market_analyze_cmd.add_argument("--timeout-seconds", type=int, default=600)
    market_analyze_cmd.add_argument("--output-dir")
    market_analyze_cmd.add_argument("--no-save", action="store_true")

    currency_analyze_cmd = sub.add_parser("currency-analyze")
    currency_analyze_cmd.add_argument("--league", required=True)
    currency_analyze_cmd.add_argument("--currency", required=True)
    currency_analyze_cmd.add_argument("--target", default="exalted")
    currency_analyze_cmd.add_argument("--status", choices=("online", "any"), default="any")
    currency_analyze_cmd.add_argument("--league-day", type=int)
    currency_analyze_cmd.add_argument("--history-limit", type=int, default=1500)
    currency_analyze_cmd.add_argument("--horizon-hours", type=int, default=24)
    currency_analyze_cmd.add_argument("--forecast-points", type=int, default=12)
    currency_analyze_cmd.add_argument("--refresh", action="store_true")
    currency_analyze_cmd.add_argument("--with-ai", action="store_true")
    currency_analyze_cmd.add_argument("--codex-bin", default="codex")
    currency_analyze_cmd.add_argument("--model")
    currency_analyze_cmd.add_argument("--timeout-seconds", type=int, default=600)
    currency_analyze_cmd.add_argument("--output-dir")
    currency_analyze_cmd.add_argument("--no-save", action="store_true")

    currency_cycles_cmd = sub.add_parser("currency-cycles")
    currency_cycles_cmd.add_argument("--league", required=True)
    currency_cycles_cmd.add_argument("--base", default="exalted")
    currency_cycles_cmd.add_argument("--targets", default="exalted,divine,chaos")
    currency_cycles_cmd.add_argument("--status", choices=("online", "any"), default="online")
    currency_cycles_cmd.add_argument("--max-steps", type=int, default=4)
    currency_cycles_cmd.add_argument("--min-margin", type=float, default=0.001)
    currency_cycles_cmd.add_argument("--fee-pct", type=float, default=0.003)
    currency_cycles_cmd.add_argument("--min-volume", type=float, default=1.0)
    currency_cycles_cmd.add_argument("--limit", type=int, default=30)
    currency_cycles_cmd.add_argument("--no-cache", action="store_true")

    market_snapshots_cmd = sub.add_parser("market-snapshots")
    market_snapshots_cmd.add_argument("--league", required=True)
    market_snapshots_cmd.add_argument("--target", default="exalted")
    market_snapshots_cmd.add_argument("--status", choices=("online", "any"), default="any")
    market_snapshots_cmd.add_argument("--categories", help="Comma-separated category ids. Default: all stackable categories plus ItemBases")
    market_snapshots_cmd.add_argument(
        "--currency-targets",
        default=None,
        help=(
            "Extra Currency targets, comma-separated. "
            f"Default: {','.join(DEFAULT_MARKET_CURRENCY_TARGETS)}; pass an empty string to disable."
        ),
    )
    market_snapshots_cmd.add_argument("--once", action="store_true")
    market_snapshots_cmd.add_argument("--interval-minutes", type=float, default=15.0)
    market_snapshots_cmd.add_argument("--early-interval-minutes", type=float, default=5.0)
    market_snapshots_cmd.add_argument("--early-days", type=float, default=2.0)
    market_snapshots_cmd.add_argument("--league-start", help="ISO timestamp; uses early interval while inside the early window")
    market_snapshots_cmd.add_argument("--max-cycles", type=int)
    market_snapshots_cmd.add_argument("--pause-seconds", type=float, default=1.0)
    market_snapshots_cmd.add_argument("--skip-unsupported", action="store_true")

    funpay_rub_cmd = sub.add_parser("funpay-rub-snapshots")
    funpay_rub_cmd.add_argument("--league", required=True)
    funpay_rub_cmd.add_argument("--target", default="divine")
    funpay_rub_cmd.add_argument("--once", action="store_true")
    funpay_rub_cmd.add_argument("--interval-minutes", type=float, default=15.0)
    funpay_rub_cmd.add_argument("--early-interval-minutes", type=float, default=5.0)
    funpay_rub_cmd.add_argument("--early-days", type=float, default=2.0)
    funpay_rub_cmd.add_argument("--league-start", help="ISO timestamp; uses early interval while inside the early window")
    funpay_rub_cmd.add_argument("--max-cycles", type=int)

    funpay_backfill_cmd = sub.add_parser("funpay-rub-backfill")
    funpay_backfill_cmd.add_argument("--batch-snapshots", type=int, default=50)
    funpay_backfill_cmd.add_argument("--max-snapshots", type=int)

    funpay_compact_cmd = sub.add_parser("funpay-rub-compact")
    funpay_compact_cmd.add_argument("--retain-days", type=int, default=7)
    funpay_compact_cmd.add_argument("--now-ts", type=float)

    compact_history_cmd = sub.add_parser("compact-history")
    compact_history_cmd.add_argument("--now-ts", type=float)

    notification_check_cmd = sub.add_parser("notifications-check")
    notification_check_cmd.add_argument("--league")

    item_text_cmd = sub.add_parser("parse-item-text")
    item_text_cmd.add_argument("--text")

    price_item_text_cmd = sub.add_parser("price-item-text")
    price_item_text_cmd.add_argument("--league", required=True)
    price_item_text_cmd.add_argument("--target", default="exalted")
    price_item_text_cmd.add_argument("--status", choices=["online", "any"], default="any")
    price_item_text_cmd.add_argument("--text")

    sub.add_parser("run")
    args = parser.parse_args()

    if args.command and args.command != "run":
        migrate()

    if args.command == "discover":
        result = asyncio.run(run_discovery(args.league, args.category))
        save_source_map(result)
        print(f"Discovery complete for {args.league}/{args.category} -> {result.method}")
    elif args.command == "sync":
        if args.all:
            asyncio.run(sync_all())
        else:
            if not args.league or not args.category:
                raise SystemExit("--league and --category required unless --all")
            asyncio.run(sync_pair(args.league, args.category))
    elif args.command == "ai-context":
        payload = asyncio.run(
            load_ai_market_context(
                league=args.league,
                category=args.category,
                target=args.target,
                status=args.status,
                league_day=args.league_day,
                limit=args.limit,
                refresh=args.refresh,
            )
        )
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "market-analyze":
        context = asyncio.run(
            load_ai_market_context(
                league=args.league,
                category=args.category,
                target=args.target,
                status=args.status,
                league_day=args.league_day,
                limit=args.limit,
                refresh=args.refresh,
            )
        )
        context.setdefault("request", {})["max_candidates"] = max(1, args.max_candidates)
        payload = run_codex_market_analysis(
            context,
            codex_bin=args.codex_bin,
            model=args.model,
            timeout_seconds=args.timeout_seconds,
            output_dir=args.output_dir,
            save=not args.no_save,
        )
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "currency-analyze":
        context = asyncio.run(
            load_currency_trend_context(
                league=args.league,
                currency_id=args.currency,
                target=args.target,
                status=args.status,
                league_day=args.league_day,
                history_limit=max(1, args.history_limit),
                horizon_hours=max(1, args.horizon_hours),
                forecast_points=max(1, args.forecast_points),
                refresh=args.refresh,
            )
        )
        if args.with_ai:
            payload = {
                "context": context,
                "ai": run_codex_market_analysis(
                    context,
                    codex_bin=args.codex_bin,
                    model=args.model,
                    timeout_seconds=args.timeout_seconds,
                    output_dir=args.output_dir,
                    save=not args.no_save,
                ),
            }
        else:
            payload = context
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "currency-cycles":
        payload = asyncio.run(
            load_currency_cycles(
                league=args.league,
                base=args.base,
                targets=split_csv(args.targets),
                status=args.status,
                max_steps=args.max_steps,
                min_margin=args.min_margin,
                fee_pct=args.fee_pct,
                min_volume=args.min_volume,
                limit=args.limit,
                use_cache=not args.no_cache,
            )
        )
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "market-snapshots":
        categories = split_csv(args.categories)
        currency_targets = split_csv(args.currency_targets) if args.currency_targets is not None else None
        if args.once:
            payload = asyncio.run(
                collect_market_snapshots(
                    league=args.league,
                    target=args.target,
                    status=args.status,
                    categories=categories or None,
                    include_unsupported=not args.skip_unsupported,
                    currency_targets=currency_targets,
                    pause_seconds=args.pause_seconds,
                    force_refresh=True,
                )
            )
            json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        else:
            def print_summary(summary):
                json.dump(summary, sys.stdout, ensure_ascii=False)
                sys.stdout.write("\n")
                sys.stdout.flush()

            asyncio.run(
                run_market_snapshot_loop(
                    league=args.league,
                    target=args.target,
                    status=args.status,
                    categories=categories or None,
                    include_unsupported=not args.skip_unsupported,
                    currency_targets=currency_targets,
                    interval_minutes=args.interval_minutes,
                    early_interval_minutes=args.early_interval_minutes,
                    early_days=args.early_days,
                    league_start_ts=parse_league_start(args.league_start),
                    pause_seconds=args.pause_seconds,
                    max_cycles=args.max_cycles,
                    on_summary=print_summary,
                )
            )
    elif args.command == "funpay-rub-snapshots":
        if args.once:
            payload = asyncio.run(
                collect_funpay_rub_market_snapshot(
                    league=args.league,
                    target_currency=args.target,
                )
            )
            json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
            sys.stdout.write("\n")
        else:
            def print_summary(summary):
                json.dump(summary, sys.stdout, ensure_ascii=False)
                sys.stdout.write("\n")
                sys.stdout.flush()

            asyncio.run(
                run_funpay_rub_snapshot_loop(
                    league=args.league,
                    target_currency=args.target,
                    interval_minutes=args.interval_minutes,
                    early_interval_minutes=args.early_interval_minutes,
                    early_days=args.early_days,
                    league_start_ts=parse_league_start(args.league_start),
                    max_cycles=args.max_cycles,
                    on_summary=print_summary,
                )
            )
    elif args.command == "funpay-rub-backfill":
        with get_session() as db:
            payload = backfill_funpay_rub_aggregates(
                db,
                batch_snapshots=args.batch_snapshots,
                max_snapshots=args.max_snapshots,
            )
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "funpay-rub-compact":
        with get_session() as db:
            payload = compact_funpay_rub_offers(
                db,
                retain_days=args.retain_days,
                now_ts=args.now_ts,
            )
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "compact-history":
        payload = compact_market_history(now_ts=args.now_ts)
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "notifications-check":
        payload = asyncio.run(process_due_telegram_notifications(league=args.league))
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "parse-item-text":
        text = args.text if args.text is not None else sys.stdin.read()
        payload = parse_item_text(text)
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "price-item-text":
        text = args.text if args.text is not None else sys.stdin.read()
        payload = asyncio.run(
            get_pasted_item_market(
                league=args.league,
                text=text,
                target=args.target,
                status=args.status,
            )
        )
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    elif args.command == "run":
        run_web()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
