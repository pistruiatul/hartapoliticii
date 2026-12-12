from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any

import requests

from scrapers.common.api_client import IngestApiClient
from scrapers.common.http_cache import CachedHttpClient
from scrapers.common.text import html_to_plain_text
from scrapers.news.discovery import discover_articles
from scrapers.news.extractor import (
    clean_article_text,
    extract_candidate_names,
    extract_qualifiers,
)
from scrapers.news.html_extract import extract_article_data, strip_tail_boilerplate
from scrapers.news.models import ArticleStub, NewsSourceConfig, ParsedArticle

logger = logging.getLogger("scrapers.news")

_BLOCK_STATUS_CODES = frozenset({403, 429})


def _write_jsonl_snapshot(
    cache_dir: Path, source_key: str, articles: list[ParsedArticle]
) -> Path:
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    out_path = cache_dir / "parsed" / f"{source_key}_{day}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for art in articles:
            fh.write(
                json.dumps(
                    {
                        "source": art.source,
                        "url": art.url,
                        "title": art.title,
                        "published_at": art.published_at.isoformat(),
                        "photo_url": art.photo_url,
                        "body_text": art.body_text,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    return out_path


def _hydrate_stubs(
    cfg: NewsSourceConfig,
    stubs: list[ArticleStub],
    http: CachedHttpClient,
) -> tuple[list[ParsedArticle], dict[str, int]]:
    parsed_articles: list[ParsedArticle] = []
    cache_hits = 0
    html_fetched = 0
    fetch_errors = 0
    rate_limited = 0
    jsonld_extracted = 0
    empty_bodies = 0
    consecutive_blocks = 0
    circuit_open = False

    for stub in stubs:
        title = stub.title
        body_text = ""
        photo_url = stub.photo_url
        published_at = stub.published_at

        if cfg.use_rss_content_encoded and stub.content_encoded:
            candidate_body = html_to_plain_text(stub.content_encoded)
            if len(candidate_body) >= cfg.min_rss_body_chars:
                body_text = candidate_body

        needs_html = (
            not body_text
            or not photo_url
            or not title
            or published_at is None
        )

        if needs_html and not circuit_open:
            try:
                html_text, from_cache = http.get_text(
                    stub.url,
                    namespace=cfg.cli_name,
                    encoding=cfg.encoding,
                    use_cache=True,
                    allow_404=True,
                    delay_seconds=cfg.delay_seconds,
                )
                consecutive_blocks = 0
                if from_cache:
                    cache_hits += 1
                else:
                    html_fetched += 1
                if html_text:
                    extracted = extract_article_data(
                        html_text,
                        body_selectors=cfg.body_selectors,
                        exclude_selectors=cfg.exclude_selectors,
                        strip_tail_patterns=cfg.strip_tail_patterns,
                        use_jsonld_body=cfg.use_jsonld_body,
                    )
                    if not body_text and extracted.body_text:
                        body_text = extracted.body_text
                        if extracted.used_jsonld:
                            jsonld_extracted += 1
                    if not photo_url and extracted.photo_url:
                        photo_url = extracted.photo_url
                    if not title and extracted.title:
                        title = extracted.title
                    if published_at is None and extracted.published_at is not None:
                        published_at = extracted.published_at
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else None
                fetch_errors += 1
                if status in _BLOCK_STATUS_CODES:
                    rate_limited += 1
                    consecutive_blocks += 1
                    logger.warning(
                        "HTTP %s fetching %s (%s) [%d/%d consecutive blocks]",
                        status,
                        stub.url,
                        cfg.cli_name,
                        consecutive_blocks,
                        cfg.max_consecutive_blocks,
                    )
                    if consecutive_blocks >= cfg.max_consecutive_blocks:
                        circuit_open = True
                        logger.warning(
                            "Opening circuit breaker for %s after %d consecutive 403/429 responses",
                            cfg.cli_name,
                            consecutive_blocks,
                        )
                else:
                    logger.warning(
                        "Failed fetching article %s (%s): %s",
                        stub.url,
                        cfg.cli_name,
                        exc,
                    )
            except Exception as exc:
                fetch_errors += 1
                logger.warning(
                    "Failed fetching article %s (%s): %s",
                    stub.url,
                    cfg.cli_name,
                    exc,
                )

        if body_text and cfg.strip_tail_patterns:
            body_text = strip_tail_boilerplate(body_text, cfg.strip_tail_patterns)

        if not title:
            continue
        if not body_text:
            empty_bodies += 1

        final_published = published_at or datetime.now(timezone.utc)
        combined_text = " ".join(
            part for part in (title, stub.description, body_text) if part
        )
        stored_body = clean_article_text(
            body_text or stub.description or title
        )[:50000]
        parsed_articles.append(
            ParsedArticle(
                source=cfg.db_source,
                url=stub.url,
                title=title,
                published_at=final_published,
                photo_url=photo_url,
                body_text=combined_text,
                stored_body=stored_body,
            )
        )

    return parsed_articles, {
        "html_fetched": html_fetched,
        "cache_hits": cache_hits,
        "fetch_errors": fetch_errors,
        "rate_limited": rate_limited,
        "jsonld_extracted": jsonld_extracted,
        "empty_bodies": empty_bodies,
    }


def run_news_source(
    cfg: NewsSourceConfig,
    http: CachedHttpClient,
    api: IngestApiClient,
    cache_dir: Path,
) -> dict[str, Any]:
    """Run discover -> hydrate/cache -> JSONL -> batch resolve -> batch ingest for one news source."""
    stubs, discovery_stats = discover_articles(cfg, http)
    parsed_articles, hydrate_stats = _hydrate_stubs(cfg, stubs, http)

    _write_jsonl_snapshot(cache_dir, cfg.cli_name, parsed_articles)

    # Extract candidate names and qualifiers for every article, then resolve in one batched API call.
    per_article_candidates: list[
        tuple[ParsedArticle, list[str], list[tuple[str, str]]]
    ] = []
    all_candidates: list[str] = []
    for art in parsed_articles:
        candidates = extract_candidate_names(art.body_text)
        qualifiers = extract_qualifiers(art.body_text, candidates)
        per_article_candidates.append((art, candidates, qualifiers))
        all_candidates.extend(candidates)

    resolved_map = api.resolve_people(all_candidates)

    payloads: list[dict[str, Any]] = []
    for art, candidates, qualifiers in per_article_candidates:
        matched_ids = sorted(
            {resolved_map[name] for name in candidates if name in resolved_map}
        )
        if not matched_ids:
            continue
        qualifier_payloads = [
            {
                "name": q_name,
                "person_id": resolved_map.get(q_name, 0),
                "qualifier": q_text,
            }
            for q_name, q_text in qualifiers
        ]
        payloads.append(
            {
                "source": art.source,
                "url": art.url,
                "title": art.title,
                "published_at": art.published_at.isoformat(),
                "photo_url": art.photo_url,
                "place": "",
                "body_text": art.stored_body
                or clean_article_text(art.body_text)[:50000],
                "person_ids": matched_ids,
                "qualifiers": qualifier_payloads,
            }
        )

    ingest_result = api.upsert_news_articles(payloads)
    return {
        **discovery_stats,
        **hydrate_stats,
        "articles_matched": len(payloads),
        **ingest_result,
    }


def inspect_news_source(
    cfg: NewsSourceConfig,
    http: CachedHttpClient,
    limit: int = 5,
    api: IngestApiClient | None = None,
) -> dict[str, Any]:
    """Discover and parse up to `limit` sample articles without writing to the Ingest API."""
    stubs, discovery_stats = discover_articles(cfg, http)
    sample_stubs = stubs[: max(1, limit)]
    parsed_articles, hydrate_stats = _hydrate_stubs(cfg, sample_stubs, http)

    resolved_map: dict[str, int] = {}
    per_article_candidates: list[tuple[ParsedArticle, list[str]]] = []
    all_candidates: list[str] = []
    for art in parsed_articles:
        candidates = extract_candidate_names(art.body_text)
        per_article_candidates.append((art, candidates))
        all_candidates.extend(candidates)

    if api is not None and all_candidates:
        resolved_map = api.resolve_people(all_candidates)

    samples: list[dict[str, Any]] = []
    for art, candidates in per_article_candidates:
        item: dict[str, Any] = {
            "source": art.source,
            "url": art.url,
            "title": art.title,
            "published_at": art.published_at.isoformat(),
            "photo_url": art.photo_url,
            "stored_body_chars": len(art.stored_body),
            "stored_body_preview": art.stored_body[:240],
            "candidate_names": candidates[:15],
        }
        if api is not None:
            item["matched_people"] = [
                {"name": name, "person_id": resolved_map[name]}
                for name in candidates
                if name in resolved_map
            ]
        samples.append(item)

    return {
        "source": cfg.cli_name,
        "db_source": cfg.db_source,
        "enabled_in_daily": cfg.enabled_in_daily,
        **discovery_stats,
        **hydrate_stats,
        "samples": samples,
    }
