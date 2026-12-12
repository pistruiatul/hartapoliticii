from datetime import datetime, timezone
import logging
import re
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup
from dateutil import parser as dateutil_parser

from scrapers.common.http_cache import CachedHttpClient
from scrapers.common.text import html_to_plain_text, normalize_whitespace, strip_diacritics
from scrapers.news.models import ArticleStub, NewsSourceConfig

logger = logging.getLogger("scrapers.news.discovery")

_CONTENT_ENCODED_TAG = "{http://purl.org/rss/1.0/modules/content/}encoded"
_MEDIA_CONTENT_TAG = "{http://search.yahoo.com/mrss/}content"
_MEDIA_THUMBNAIL_TAG = "{http://search.yahoo.com/mrss/}thumbnail"


def parse_pub_date(raw: str) -> datetime | None:
    """Parse an RSS/ISO publication date string into UTC, or return None if missing/invalid."""
    if not raw or not raw.strip():
        return None
    try:
        dt = dateutil_parser.parse(raw.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _normalize_category(value: str) -> str:
    return normalize_whitespace(strip_diacritics(value)).lower()


def _canonical_url_key(url: str) -> str:
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/")
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}{query}"


def _extract_rss_image(item: ET.Element) -> str:
    enclosure = item.find("enclosure")
    if enclosure is not None:
        url = (enclosure.attrib.get("url") or "").strip()
        if url:
            return url
    for tag in (_MEDIA_CONTENT_TAG, _MEDIA_THUMBNAIL_TAG):
        media = item.find(tag)
        if media is not None:
            url = (media.attrib.get("url") or "").strip()
            if url:
                return url
    return ""


def _matches_filters(
    url: str,
    categories: tuple[str, ...],
    include_categories: tuple[str, ...],
    include_url_prefixes: tuple[str, ...],
    exclude_url_prefixes: tuple[str, ...],
) -> bool:
    path = urlparse(url).path.lower()
    for prefix in exclude_url_prefixes:
        if path.startswith(prefix.lower()):
            return False

    if not include_categories and not include_url_prefixes:
        return True

    # When both category and URL prefix filters are configured, matching either keeps the item
    # resilient against CMS category label renames while remaining scoped to the target section.
    if include_categories:
        wanted = {_normalize_category(c) for c in include_categories if c.strip()}
        item_cats = {_normalize_category(c) for c in categories if c.strip()}
        if item_cats & wanted:
            return True

    if include_url_prefixes:
        for prefix in include_url_prefixes:
            if path.startswith(prefix.lower()):
                return True

    return False


def parse_rss_stubs(
    raw_xml: bytes,
    max_items: int = 50,
    include_categories: tuple[str, ...] = (),
    include_url_prefixes: tuple[str, ...] = (),
    exclude_url_prefixes: tuple[str, ...] = (),
) -> tuple[list[ArticleStub], int]:
    """Parse RSS 2.0 XML into ArticleStubs, applying category/URL filters BEFORE max_items."""
    root = ET.fromstring(raw_xml)
    raw_items = root.findall(".//item")
    stubs: list[ArticleStub] = []
    seen: set[str] = set()

    for item in raw_items:
        title = normalize_whitespace(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        categories = tuple(
            normalize_whitespace(c.text or "")
            for c in item.findall("category")
            if (c.text or "").strip()
        )
        if not _matches_filters(
            link,
            categories=categories,
            include_categories=include_categories,
            include_url_prefixes=include_url_prefixes,
            exclude_url_prefixes=exclude_url_prefixes,
        ):
            continue

        key = _canonical_url_key(link)
        if key in seen:
            continue
        seen.add(key)

        pub_raw = (item.findtext("pubDate") or "").strip()
        desc = html_to_plain_text(item.findtext("description") or "")
        content_encoded = (item.findtext(_CONTENT_ENCODED_TAG) or "").strip()
        photo = _extract_rss_image(item)
        stubs.append(
            ArticleStub(
                url=link,
                title=title,
                published_at=parse_pub_date(pub_raw),
                description=desc,
                content_encoded=content_encoded,
                photo_url=photo,
                categories=categories,
                discovered_via="rss",
            )
        )
        if len(stubs) >= max_items:
            break

    return stubs, len(raw_items)


def parse_html_listing(
    html_text: str,
    base_url: str,
    link_selectors: tuple[str, ...],
    url_pattern: str = "",
    exclude_url_prefixes: tuple[str, ...] = (),
    max_items: int = 50,
) -> list[ArticleStub]:
    """Extract ordered, deduplicated article stubs from an HTML section page."""
    soup = BeautifulSoup(html_text, "lxml")
    compiled_re = re.compile(url_pattern) if url_pattern else None
    selectors = link_selectors or ("a[href]",)

    stubs: list[ArticleStub] = []
    seen: set[str] = set()

    for selector in selectors:
        anchors = soup.select(selector)
        if not anchors:
            continue
        for anchor in anchors:
            href = (anchor.get("href") or "").strip()
            if not href or href.startswith("#") or href.startswith("javascript:"):
                continue
            full_url = urljoin(base_url, href).split("#", 1)[0]
            parsed = urlparse(full_url)
            if parsed.scheme not in ("http", "https"):
                continue
            path_lower = parsed.path.lower()
            if any(path_lower.startswith(p.lower()) for p in exclude_url_prefixes):
                continue
            if compiled_re and not compiled_re.search(full_url):
                continue

            key = _canonical_url_key(full_url)
            if key in seen:
                continue
            seen.add(key)

            title = normalize_whitespace(
                str(anchor.get("title") or "") or anchor.get_text(" ", strip=True)
            )
            stubs.append(
                ArticleStub(
                    url=full_url,
                    title=title,
                    discovered_via="html_listing",
                )
            )
            if len(stubs) >= max_items:
                return stubs
        if stubs:
            break

    return stubs


def discover_articles(
    cfg: NewsSourceConfig, http: CachedHttpClient
) -> tuple[list[ArticleStub], dict[str, int]]:
    """Run RSS, HTML listing, or hybrid discovery according to NewsSourceConfig."""
    if not cfg.feed_url and not cfg.listing_url:
        raise ValueError(f"Source {cfg.cli_name!r} requires feed_url and/or listing_url")

    rss_stubs: list[ArticleStub] = []
    listing_stubs: list[ArticleStub] = []
    feed_items_raw = 0
    errors: list[Exception] = []

    if cfg.feed_url:
        try:
            raw_rss, _ = http.get_bytes(
                cfg.feed_url,
                namespace=cfg.cli_name,
                use_cache=False,
                delay_seconds=cfg.delay_seconds,
            )
            assert raw_rss is not None
            rss_stubs, feed_items_raw = parse_rss_stubs(
                raw_rss,
                max_items=cfg.max_items,
                include_categories=cfg.include_categories,
                include_url_prefixes=cfg.include_url_prefixes,
                exclude_url_prefixes=cfg.exclude_url_prefixes,
            )
        except Exception as exc:
            errors.append(exc)
            if not cfg.listing_url:
                raise
            logger.warning(
                "RSS discovery failed for %s (%s); falling back to HTML listing",
                cfg.cli_name,
                exc,
            )

    if cfg.listing_url:
        try:
            listing_html, _ = http.get_text(
                cfg.listing_url,
                namespace=cfg.cli_name,
                encoding=cfg.encoding,
                use_cache=False,
                delay_seconds=cfg.delay_seconds,
            )
            assert listing_html is not None
            listing_stubs = parse_html_listing(
                listing_html,
                base_url=cfg.listing_url,
                link_selectors=cfg.listing_link_selectors,
                url_pattern=cfg.listing_url_pattern,
                exclude_url_prefixes=cfg.exclude_url_prefixes,
                max_items=cfg.max_items,
            )
        except Exception as exc:
            errors.append(exc)
            if not rss_stubs:
                raise
            logger.warning(
                "HTML listing discovery failed for %s (%s); continuing with %d RSS items",
                cfg.cli_name,
                exc,
                len(rss_stubs),
            )

    # Merge RSS + HTML listing by canonical URL. RSS stubs take precedence on overlap
    # because they carry structured pubDate, description, content:encoded, and enclosure photo.
    merged: list[ArticleStub] = []
    seen: set[str] = set()
    for stub in (*rss_stubs, *listing_stubs):
        key = _canonical_url_key(stub.url)
        if key in seen:
            continue
        seen.add(key)
        merged.append(stub)
        if len(merged) >= cfg.max_items:
            break

    stats = {
        "feed_items_raw": feed_items_raw,
        "feed_items_filtered": len(rss_stubs),
        "listing_items": len(listing_stubs),
        "feed_items": len(merged),
    }
    return merged, stats
