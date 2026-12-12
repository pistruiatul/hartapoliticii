import argparse
import json
import logging
from typing import Any

from scrapers.common.api_client import IngestApiClient
from scrapers.common.config import ScraperConfig
from scrapers.common.http_cache import CachedHttpClient, prune_cache
from scrapers.gov_cabinet.scraper import run_gov_cabinet
from scrapers.news.pipeline import inspect_news_source, run_news_source
from scrapers.news.sentiment import JevSentimentClient, run_news_sentiment
from scrapers.news.sources import NEWS_SOURCES
from scrapers.parliament_281.scraper import run_parliament_281
from scrapers.thumbs.generate import generate_thumbnails

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("scrapers.cli")

# Default scheduled sources verified live and unblocked from AWS eu-central-1.
# parliament_281 runs first so newly synced 2020/2024 MPs are immediately indexed for news matching.
# sentiment runs last to classify any newly ingested articles when TYPESAFE_API_KEY is configured.
# Opt-in sources (enabled_in_daily=False, e.g. libertatea; plus gov_cabinet) are available via --source.
DAILY_NEWS_SOURCES = [
    name for name, src in NEWS_SOURCES.items() if src.enabled_in_daily
]
OPT_IN_NEWS_SOURCES = [
    name for name, src in NEWS_SOURCES.items() if not src.enabled_in_daily
]
DEFAULT_DAILY_SOURCES = ["parliament_281", *DAILY_NEWS_SOURCES, "sentiment"]
ALL_SOURCES = [*DEFAULT_DAILY_SOURCES, *OPT_IN_NEWS_SOURCES, "gov_cabinet"]


def _run_sentiment_stage(
    api: IngestApiClient,
    cfg: ScraperConfig,
    limit: int | None = None,
    rubric_version: str | None = None,
    reclassify: bool = False,
    since_days: int = 30,
    collect_samples: bool = False,
) -> dict[str, Any]:
    if not cfg.typesafe_api_key:
        logger.info("Skipping sentiment classification (TYPESAFE_API_KEY not set)")
        return {"skipped": True, "reason": "TYPESAFE_API_KEY not set", "upserted": 0}
    jev = JevSentimentClient(
        api_key=cfg.typesafe_api_key,
        api_url=cfg.typesafe_api_url,
        model=cfg.typesafe_model,
    )
    return run_news_sentiment(
        api=api,
        jev=jev,
        limit=limit if limit is not None else cfg.sentiment_batch_limit,
        rubric_version=rubric_version or cfg.sentiment_rubric_version,
        reclassify=reclassify,
        since_days=since_days,
        collect_samples=collect_samples,
    )


def _run_source(
    name: str,
    http: CachedHttpClient,
    api: IngestApiClient,
    cfg: ScraperConfig,
) -> dict[str, Any]:
    if name == "parliament_281":
        return run_parliament_281(http=http, api=api, cache_dir=cfg.cache_dir)
    if name in NEWS_SOURCES:
        return run_news_source(NEWS_SOURCES[name], http=http, api=api, cache_dir=cfg.cache_dir)
    if name == "sentiment":
        return _run_sentiment_stage(api=api, cfg=cfg)
    if name == "gov_cabinet":
        return run_gov_cabinet(http=http, api=api, cache_dir=cfg.cache_dir)
    raise ValueError(f"Unknown source: {name}")


def cmd_run(args: argparse.Namespace) -> int:
    cfg = ScraperConfig.from_env()
    http = CachedHttpClient(
        cache_dir=cfg.cache_dir,
        user_agent=cfg.user_agent,
        timeout_seconds=cfg.timeout_seconds,
        delay_seconds=cfg.delay_seconds,
    )
    api = IngestApiClient(
        base_url=cfg.ingest_api_url,
        token=cfg.ingest_api_token,
        dry_run=args.dry_run,
    )

    health = api.health()
    logger.info(
        "Ingest API healthy (%s people indexed)", health.get("people_indexed")
    )

    selected = list(DEFAULT_DAILY_SOURCES) if args.all else list(args.source or [])
    if not selected:
        logger.error("Specify --all or one or more --source values (%s)", ", ".join(ALL_SOURCES))
        return 2

    results: dict[str, Any] = {}
    errors: list[dict[str, str]] = []
    total_inserted = 0

    for name in selected:
        try:
            logger.info("Running scraper: %s (dry_run=%s)", name, args.dry_run)
            res = _run_source(name, http=http, api=api, cfg=cfg)
            results[name] = res
            total_inserted += (
                int(res.get("inserted", 0))
                + int(res.get("people_created", 0))
                + int(res.get("facts_upserted", 0))
                + int(res.get("upserted", 0))
            )
            logger.info("Finished %s: %s", name, res)
        except Exception as exc:
            logger.exception("Scraper %s failed: %s", name, exc)
            errors.append({"source": name, "error": str(exc)})

    pruned = 0
    if args.prune_cache_days > 0:
        pruned = prune_cache(cfg.cache_dir, max_age_days=args.prune_cache_days)
        if pruned:
            logger.info("Pruned %d cached files older than %d days", pruned, args.prune_cache_days)

    summary = {
        "dry_run": args.dry_run,
        "total_inserted": total_inserted,
        "cache_pruned": pruned,
        "sources": results,
        "errors": errors,
    }
    if args.json_summary:
        print(json.dumps(summary, ensure_ascii=False))

    # Fail only if every requested source errored; partial upstream outages stay non-fatal for daily cron.
    if errors and len(errors) == len(selected):
        return 1
    return 0


def cmd_sentiment(args: argparse.Namespace) -> int:
    cfg = ScraperConfig.from_env()
    if not cfg.typesafe_api_key:
        logger.error("TYPESAFE_API_KEY environment variable is required")
        return 2
    api = IngestApiClient(
        base_url=cfg.ingest_api_url,
        token=cfg.ingest_api_token,
        dry_run=args.dry_run,
    )
    api.health()
    res = _run_sentiment_stage(
        api=api,
        cfg=cfg,
        limit=args.limit,
        rubric_version=args.rubric_version or cfg.sentiment_rubric_version,
        reclassify=args.reclassify,
        since_days=args.since_days,
        collect_samples=args.show_samples,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2 if args.show_samples else None))
    return 1 if res.get("errors", 0) and not res.get("articles_classified", 0) else 0


def cmd_inspect(args: argparse.Namespace) -> int:
    cfg = ScraperConfig.from_env()
    http = CachedHttpClient(
        cache_dir=cfg.cache_dir,
        user_agent=cfg.user_agent,
        timeout_seconds=cfg.timeout_seconds,
        delay_seconds=cfg.delay_seconds,
    )
    api: IngestApiClient | None = None
    if args.resolve:
        api = IngestApiClient(
            base_url=cfg.ingest_api_url,
            token=cfg.ingest_api_token,
            dry_run=True,
        )
        api.health()

    res = inspect_news_source(
        NEWS_SOURCES[args.source],
        http=http,
        limit=args.limit,
        api=api,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_thumbs(args: argparse.Namespace) -> int:
    cfg = ScraperConfig.from_env()
    res = generate_thumbnails(cfg.images_dir, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res["errors"] == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scrapers",
        description="Harta Politicii standalone Python 3 scrapers",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run one or more scrapers against the Ingest API")
    run_p.add_argument("--all", action="store_true", help="Run all default daily sources")
    run_p.add_argument(
        "--source",
        action="append",
        choices=ALL_SOURCES,
        help="Specific source to run (repeatable)",
    )
    run_p.add_argument("--dry-run", action="store_true", help="Parse and resolve without writing to the API")
    run_p.add_argument("--json-summary", action="store_true", help="Print machine-readable JSON summary to stdout")
    run_p.add_argument("--prune-cache-days", type=int, default=14, help="Prune cache files older than N days (0 disables)")
    run_p.set_defaults(func=cmd_run)

    sent_p = sub.add_parser(
        "sentiment",
        help="Classify politician favorability for ingested news articles using TypeSafe JEV",
    )
    sent_p.add_argument("--limit", type=int, default=50, help="Max articles to classify")
    sent_p.add_argument("--since-days", type=int, default=30, help="Only consider articles from the last N days (0 = all)")
    sent_p.add_argument("--rubric-version", type=str, default="", help="Override SENTIMENT_RUBRIC_VERSION")
    sent_p.add_argument("--reclassify", action="store_true", help="Reclassify articles scored under a different rubric version")
    sent_p.add_argument("--dry-run", action="store_true", help="Call JEV without persisting results to Ingest API")
    sent_p.add_argument("--show-samples", action="store_true", help="Include per-article decisions in JSON output for calibration")
    sent_p.set_defaults(func=cmd_sentiment)

    inspect_p = sub.add_parser(
        "inspect",
        help="Dry-parse sample articles from one news source (no DB writes; Ingest API optional)",
    )
    inspect_p.add_argument(
        "--source",
        required=True,
        choices=list(NEWS_SOURCES.keys()),
        help="News source to inspect",
    )
    inspect_p.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Maximum sample articles to hydrate and display",
    )
    inspect_p.add_argument(
        "--resolve",
        action="store_true",
        help="Also resolve extracted candidate names against the local Ingest API",
    )
    inspect_p.set_defaults(func=cmd_inspect)

    thumbs_p = sub.add_parser("thumbs", help="Generate missing people_tiny and people_medium thumbnails")
    thumbs_p.add_argument("--dry-run", action="store_true", help="Count missing thumbnails without writing")
    thumbs_p.set_defaults(func=cmd_thumbs)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
