from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
from dateutil import parser as dateutil_parser

from scrapers.common.api_client import IngestApiClient
from scrapers.common.http_cache import CachedHttpClient
from scrapers.common.text import html_to_plain_text, normalize_whitespace
from scrapers.news.extractor import (
    clean_article_text,
    extract_candidate_names,
    extract_qualifiers,
)

logger = logging.getLogger("scrapers.news")

_CONTENT_ENCODED_TAG = "{http://purl.org/rss/1.0/modules/content/}encoded"
_MEDIA_CONTENT_TAG = "{http://search.yahoo.com/mrss/}content"


@dataclass(frozen=True)
class RssSourceConfig:
    cli_name: str
    db_source: str
    feed_url: str
    body_selectors: tuple[str, ...]
    use_rss_content_encoded: bool = False
    encoding: str = "utf-8"
    max_items: int = 50


@dataclass
class ParsedArticle:
    source: str
    url: str
    title: str
    published_at: datetime
    photo_url: str
    body_text: str
    stored_body: str = ""


def _parse_pub_date(raw: str) -> datetime:
    if not raw or not raw.strip():
        return datetime.now(timezone.utc)
    try:
        dt = dateutil_parser.parse(raw.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _extract_rss_image(item: ET.Element) -> str:
    enclosure = item.find("enclosure")
    if enclosure is not None:
        url = (enclosure.attrib.get("url") or "").strip()
        if url:
            return url
    media = item.find(_MEDIA_CONTENT_TAG)
    if media is not None:
        url = (media.attrib.get("url") or "").strip()
        if url:
            return url
    return ""


def parse_rss_items(raw_xml: bytes, max_items: int = 50) -> list[dict[str, Any]]:
    root = ET.fromstring(raw_xml)
    items: list[dict[str, Any]] = []
    for item in root.findall(".//item")[:max_items]:
        title = normalize_whitespace(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        pub_raw = (item.findtext("pubDate") or "").strip()
        desc = html_to_plain_text(item.findtext("description") or "")
        content_encoded = (item.findtext(_CONTENT_ENCODED_TAG) or "").strip()
        photo = _extract_rss_image(item)
        items.append(
            {
                "title": title,
                "url": link,
                "published_at": _parse_pub_date(pub_raw),
                "description": desc,
                "content_encoded": content_encoded,
                "photo_url": photo,
            }
        )
    return items


def extract_article_from_html(
    html_text: str, body_selectors: tuple[str, ...]
) -> tuple[str, str]:
    """Extract (body_plain_text, og_image_url) from an article HTML document."""
    soup = BeautifulSoup(html_text, "lxml")

    og_image = ""
    og_tag = soup.find("meta", attrs={"property": "og:image"})
    if og_tag and og_tag.get("content"):
        og_image = str(og_tag["content"]).strip()

    for tag in soup(["script", "style", "noscript", "iframe", "aside", "nav"]):
        tag.decompose()

    body_text = ""
    for selector in body_selectors:
        container = soup.select_one(selector)
        if container is None:
            continue
        paragraphs = [
            normalize_whitespace(p.get_text(" ", strip=True))
            for p in container.find_all("p")
        ]
        paragraphs = [p for p in paragraphs if p]
        if paragraphs:
            body_text = " ".join(paragraphs)
            break
        fallback = normalize_whitespace(container.get_text(" ", strip=True))
        if fallback:
            body_text = fallback
            break

    return body_text, og_image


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


def run_rss_source(
    cfg: RssSourceConfig,
    http: CachedHttpClient,
    api: IngestApiClient,
    cache_dir: Path,
) -> dict[str, Any]:
    """Run fetch -> cache -> JSONL -> batch resolve -> batch ingest for one RSS news source."""
    raw_rss, _ = http.get_bytes(
        cfg.feed_url, namespace=cfg.cli_name, use_cache=False
    )
    assert raw_rss is not None
    feed_items = parse_rss_items(raw_rss, max_items=cfg.max_items)

    parsed_articles: list[ParsedArticle] = []
    cache_hits = 0
    html_fetched = 0
    fetch_errors = 0

    for item in feed_items:
        body_text = ""
        photo_url = item["photo_url"]

        if cfg.use_rss_content_encoded and item["content_encoded"]:
            body_text = html_to_plain_text(item["content_encoded"])

        if not body_text or not photo_url:
            try:
                html_text, from_cache = http.get_text(
                    item["url"],
                    namespace=cfg.cli_name,
                    encoding=cfg.encoding,
                    use_cache=True,
                    allow_404=True,
                )
                if from_cache:
                    cache_hits += 1
                else:
                    html_fetched += 1
                if html_text:
                    extracted_body, og_image = extract_article_from_html(
                        html_text, cfg.body_selectors
                    )
                    if not body_text and extracted_body:
                        body_text = extracted_body
                    if not photo_url and og_image:
                        photo_url = og_image
            except Exception as exc:
                fetch_errors += 1
                logger.warning(
                    "Failed fetching article %s (%s): %s",
                    item["url"],
                    cfg.cli_name,
                    exc,
                )

        combined_text = " ".join(
            part for part in (item["title"], item["description"], body_text) if part
        )
        stored_body = clean_article_text(body_text or item["description"] or item["title"])[:50000]
        parsed_articles.append(
            ParsedArticle(
                source=cfg.db_source,
                url=item["url"],
                title=item["title"],
                published_at=item["published_at"],
                photo_url=photo_url,
                body_text=combined_text,
                stored_body=stored_body,
            )
        )

    _write_jsonl_snapshot(cache_dir, cfg.cli_name, parsed_articles)

    # Extract candidate names and qualifiers for every article, then resolve in one batched API call.
    per_article_candidates: list[tuple[ParsedArticle, list[str], list[tuple[str, str]]]] = []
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
                "body_text": art.stored_body or clean_article_text(art.body_text)[:50000],
                "person_ids": matched_ids,
                "qualifiers": qualifier_payloads,
            }
        )

    ingest_result = api.upsert_news_articles(payloads)
    return {
        "feed_items": len(feed_items),
        "html_fetched": html_fetched,
        "cache_hits": cache_hits,
        "fetch_errors": fetch_errors,
        "articles_matched": len(payloads),
        **ingest_result,
    }
