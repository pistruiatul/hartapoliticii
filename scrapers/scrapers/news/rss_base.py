"""Backwards-compatible facade over the modular news pipeline."""

from datetime import datetime, timezone
from typing import Any

from scrapers.news.discovery import parse_pub_date, parse_rss_stubs
from scrapers.news.html_extract import extract_article_from_html
from scrapers.news.models import NewsSourceConfig, ParsedArticle
from scrapers.news.pipeline import run_news_source

RssSourceConfig = NewsSourceConfig
run_rss_source = run_news_source


def parse_rss_items(raw_xml: bytes, max_items: int = 50) -> list[dict[str, Any]]:
    """Parse RSS XML into legacy dict records (kept for backwards compatibility)."""
    stubs, _ = parse_rss_stubs(raw_xml, max_items=max_items)
    return [
        {
            "title": stub.title,
            "url": stub.url,
            "published_at": stub.published_at or datetime.now(timezone.utc),
            "description": stub.description,
            "content_encoded": stub.content_encoded,
            "photo_url": stub.photo_url,
        }
        for stub in stubs
    ]


__all__ = [
    "NewsSourceConfig",
    "ParsedArticle",
    "RssSourceConfig",
    "extract_article_from_html",
    "parse_pub_date",
    "parse_rss_items",
    "run_news_source",
    "run_rss_source",
]
