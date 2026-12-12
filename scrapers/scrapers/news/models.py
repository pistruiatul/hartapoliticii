from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class NewsSourceConfig:
    """Declarative configuration for a news source (RSS, HTML listing, or hybrid)."""

    cli_name: str
    db_source: str
    body_selectors: tuple[str, ...]
    feed_url: str = ""
    listing_url: str = ""
    listing_link_selectors: tuple[str, ...] = ()
    listing_url_pattern: str = ""
    include_categories: tuple[str, ...] = ()
    include_url_prefixes: tuple[str, ...] = ()
    exclude_url_prefixes: tuple[str, ...] = ()
    exclude_selectors: tuple[str, ...] = ()
    strip_tail_patterns: tuple[str, ...] = ()
    use_rss_content_encoded: bool = False
    min_rss_body_chars: int = 0
    use_jsonld_body: bool = False
    encoding: str = "utf-8"
    max_items: int = 50
    delay_seconds: float | None = None
    max_consecutive_blocks: int = 3
    enabled_in_daily: bool = True


@dataclass
class ArticleStub:
    """Candidate article produced by RSS or HTML section discovery before HTML hydration."""

    url: str
    title: str = ""
    published_at: datetime | None = None
    description: str = ""
    content_encoded: str = ""
    photo_url: str = ""
    categories: tuple[str, ...] = ()
    discovered_via: str = "rss"


@dataclass
class ParsedArticle:
    """Fully hydrated article ready for NER extraction and Ingest API upload."""

    source: str
    url: str
    title: str
    published_at: datetime
    photo_url: str
    body_text: str
    stored_body: str = ""
