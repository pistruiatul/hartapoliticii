from dataclasses import dataclass
from datetime import datetime
import json
import re
from typing import Any

from bs4 import BeautifulSoup

from scrapers.common.text import normalize_whitespace
from scrapers.news.discovery import parse_pub_date

_NEWS_ARTICLE_TYPES = frozenset({"NewsArticle", "Article", "ReportageNewsArticle"})
_MIN_JSONLD_BODY_CHARS = 120


@dataclass(frozen=True)
class HtmlArticleData:
    title: str = ""
    body_text: str = ""
    photo_url: str = ""
    published_at: datetime | None = None
    used_jsonld: bool = False


def _extract_jsonld_image(raw_image: Any) -> str:
    if isinstance(raw_image, str):
        return raw_image.strip()
    if isinstance(raw_image, dict):
        return str(raw_image.get("url") or "").strip()
    if isinstance(raw_image, list):
        for item in raw_image:
            found = _extract_jsonld_image(item)
            if found:
                return found
    return ""


def _iter_jsonld_objects(data: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(data, list):
        for item in data:
            found.extend(_iter_jsonld_objects(item))
    elif isinstance(data, dict):
        if "@graph" in data and isinstance(data["@graph"], list):
            found.extend(_iter_jsonld_objects(data["@graph"]))
        found.append(data)
    return found


def _extract_jsonld_article(soup: BeautifulSoup) -> dict[str, Any]:
    """Extract structured NewsArticle metadata (headline, articleBody, datePublished, image)."""
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = (script.string or script.get_text() or "").strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except Exception:
            continue
        for obj in _iter_jsonld_objects(parsed):
            raw_type = obj.get("@type")
            types = raw_type if isinstance(raw_type, list) else [raw_type]
            if any(t in _NEWS_ARTICLE_TYPES for t in types):
                return {
                    "title": normalize_whitespace(str(obj.get("headline") or "")),
                    "body": normalize_whitespace(str(obj.get("articleBody") or "")),
                    "date": parse_pub_date(str(obj.get("datePublished") or "")),
                    "image": _extract_jsonld_image(obj.get("image")),
                }
    return {}


def _extract_meta_date(soup: BeautifulSoup) -> datetime | None:
    meta_specs = (
        {"property": "article:published_time"},
        {"name": "publish-date"},
        {"itemprop": "datePublished"},
        {"property": "og:published_time"},
    )
    for attrs in meta_specs:
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            dt = parse_pub_date(str(tag["content"]))
            if dt is not None:
                return dt
    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag:
        return parse_pub_date(str(time_tag.get("datetime") or ""))
    return None


def strip_tail_boilerplate(text: str, patterns: tuple[str, ...]) -> str:
    """Apply per-source regex patterns to strip trailing bylines or footer prompts."""
    result = text
    for pattern in patterns:
        result = re.sub(pattern, "", result, flags=re.IGNORECASE).strip()
    return normalize_whitespace(result)


def extract_article_data(
    html_text: str,
    body_selectors: tuple[str, ...],
    exclude_selectors: tuple[str, ...] = (),
    strip_tail_patterns: tuple[str, ...] = (),
    use_jsonld_body: bool = False,
) -> HtmlArticleData:
    """Extract structured title, body, image, and date from an article HTML document."""
    soup = BeautifulSoup(html_text, "lxml")

    # Read structured JSON-LD and meta tags before decomposing <script> tags.
    jsonld = _extract_jsonld_article(soup)

    og_image = ""
    og_tag = soup.find("meta", attrs={"property": "og:image"})
    if og_tag and og_tag.get("content"):
        og_image = str(og_tag["content"]).strip()
    photo_url = og_image or jsonld.get("image", "")

    og_title_tag = soup.find("meta", attrs={"property": "og:title"})
    og_title = (
        normalize_whitespace(str(og_title_tag["content"]))
        if og_title_tag and og_title_tag.get("content")
        else ""
    )
    h1_tag = soup.find("h1")
    h1_title = normalize_whitespace(h1_tag.get_text(" ", strip=True)) if h1_tag else ""
    title = jsonld.get("title", "") or h1_title or og_title

    published_at = jsonld.get("date") or _extract_meta_date(soup)

    used_jsonld = False
    body_text = ""
    if use_jsonld_body and len(jsonld.get("body", "")) >= _MIN_JSONLD_BODY_CHARS:
        body_text = jsonld["body"]
        used_jsonld = True
    else:
        for tag in soup(["script", "style", "noscript", "iframe", "aside", "nav"]):
            tag.decompose()
        for excl in exclude_selectors:
            for bad in soup.select(excl):
                bad.decompose()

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

    if body_text and strip_tail_patterns:
        body_text = strip_tail_boilerplate(body_text, strip_tail_patterns)

    return HtmlArticleData(
        title=title,
        body_text=body_text,
        photo_url=photo_url,
        published_at=published_at,
        used_jsonld=used_jsonld,
    )


def extract_article_from_html(
    html_text: str,
    body_selectors: tuple[str, ...],
    exclude_selectors: tuple[str, ...] = (),
    strip_tail_patterns: tuple[str, ...] = (),
    use_jsonld_body: bool = False,
) -> tuple[str, str]:
    """Backwards-compatible helper returning (body_plain_text, og_image_url)."""
    data = extract_article_data(
        html_text,
        body_selectors=body_selectors,
        exclude_selectors=exclude_selectors,
        strip_tail_patterns=strip_tail_patterns,
        use_jsonld_body=use_jsonld_body,
    )
    return data.body_text, data.photo_url
