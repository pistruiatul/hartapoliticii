from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from scrapers.common.api_client import IngestApiClient
from scrapers.common.http_cache import CachedHttpClient
from scrapers.common.text import normalize_whitespace

CABINET_URL = "https://gov.ro/ro/guvernul/cabinetul-de-ministri"


def _normalize_title(raw_title: str) -> str:
    clean = normalize_whitespace(raw_title)
    if not clean:
        return ""
    # Legacy PHP mods/gov_ro_compact.php looks up exact 'Prim-ministru' and strips 'Ministrul '.
    lowered = clean.lower()
    if lowered == "prim-ministru" or lowered.startswith("prim-ministru,"):
        return "Prim-ministru"
    return clean[0].upper() + clean[1:]


def parse_cabinet_html(
    html_text: str, base_url: str = CABINET_URL
) -> list[dict[str, str]]:
    soup = BeautifulSoup(html_text, "lxml")
    members: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for card in soup.select("div.ministriiDescriere"):
        link_el = card.select_one("h3 a[href]")
        title_el = card.select_one("p")
        if not link_el or not title_el:
            continue
        name = normalize_whitespace(link_el.get_text(" ", strip=True))
        title = _normalize_title(title_el.get_text(" ", strip=True))
        url = urljoin(base_url, str(link_el["href"]).strip())
        if not name or not title:
            continue
        key = (name, title)
        if key in seen:
            continue
        seen.add(key)
        members.append({"name": name, "title": title, "url": url})

    return members


def run_gov_cabinet(
    http: CachedHttpClient,
    api: IngestApiClient,
    cache_dir: Path,
) -> dict[str, Any]:
    html_text, _ = http.get_text(
        CABINET_URL, namespace="gov_cabinet", encoding="utf-8", use_cache=False
    )
    assert html_text is not None
    members = parse_cabinet_html(html_text, base_url=CABINET_URL)

    now = datetime.now(timezone.utc)
    snapshot = cache_dir / "parsed" / f"gov_cabinet_{now.strftime('%Y%m%d')}.json"
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snapshot.write_text(
        json.dumps(members, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    result = api.upsert_cabinet_members(now.isoformat(), members)
    return {"members_parsed": len(members), **result}
