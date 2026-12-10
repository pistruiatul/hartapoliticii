from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
from typing import Any

from scrapers.common.api_client import IngestApiClient
from scrapers.common.http_cache import CachedHttpClient
from scrapers.common.text import normalize_whitespace, strip_diacritics

logger = logging.getLogger("scrapers.parliament_281")

API_BASE = "https://281.ro/api"
SITE_BASE = "https://281.ro"
DEFAULT_LEGISLATURES = (2020, 2024)
CHAMBERS = ("deputies", "senators")
_HYPHEN_LOWER_RE = re.compile(r"(?<=-)([^\W\d_])")


def _fix_hyphen_casing(name: str) -> str:
    """Capitalize the letter immediately after a hyphen inside capitalized name tokens."""
    fixed_tokens: list[str] = []
    for tok in name.split():
        if "-" in tok and tok[0].isupper():
            tok = _HYPHEN_LOWER_RE.sub(lambda m: m.group(1).upper(), tok)
        fixed_tokens.append(tok)
    return " ".join(fixed_tokens)


def normalize_281_full_name(full_name: str, chamber: str) -> str:
    """Normalize 281.ro fullName into 'GivenName(s) Surname' order with proper hyphen casing.

    281.ro mirrors cdep.ro ('Surname GivenName(s)') for deputies, while senat.ro
    already uses 'GivenName(s) Surname' for senators.
    """
    cleaned = _fix_hyphen_casing(normalize_whitespace(full_name))
    if not cleaned:
        return ""
    if chamber != "deputies":
        return cleaned
    tokens = cleaned.split(" ")
    if len(tokens) < 2:
        return cleaned
    if (
        len(tokens) == 3
        and "-" in tokens[2]
        and "-" not in tokens[0]
        and "-" not in tokens[1]
    ):
        return f"{tokens[2]} {tokens[0]} {tokens[1]}"
    return f"{' '.join(tokens[1:])} {tokens[0]}"


def parse_281_members(
    raw_items: list[dict[str, Any]], chamber: str, legislature: int
) -> list[dict[str, Any]]:
    """Normalize static JSON records from 281.ro into /v1/parliament/members payloads."""
    members: list[dict[str, Any]] = []
    for item in raw_items:
        full_name = normalize_281_full_name(str(item.get("fullName") or ""), chamber)
        if not full_name:
            continue

        committees: list[str] = []
        for entry in item.get("committees") or []:
            if not isinstance(entry, dict):
                continue
            cname = normalize_whitespace(str(entry.get("name") or ""))
            role = normalize_whitespace(str(entry.get("role") or ""))
            if cname:
                committees.append(f"{cname} ({role})" if role else cname)

        links = item.get("links") if isinstance(item.get("links"), dict) else {}
        slug = str(item.get("slug") or "").strip()
        profile_url = f"{SITE_BASE}/{chamber}/{legislature}/{slug}" if slug else ""

        members.append(
            {
                "chamber": chamber,
                "legislature": legislature,
                "full_name": full_name,
                "party": normalize_whitespace(str(item.get("party") or "")),
                "county": normalize_whitespace(str(item.get("county") or "")),
                "source_url": str(item.get("sourceUrl") or "").strip(),
                "profile_url": profile_url,
                "photo_url": str(item.get("photoUrl") or "").strip(),
                "birth_date": str(item.get("birthDate") or "").strip(),
                "wealth_url": str(links.get("wealthDeclarations") or "").strip(),
                "committees": committees[:20],
            }
        )
    return members


def run_parliament_281(
    http: CachedHttpClient,
    api: IngestApiClient,
    cache_dir: Path,
    legislatures: tuple[int, ...] = DEFAULT_LEGISLATURES,
) -> dict[str, Any]:
    """Fetch Romanian Parliament rosters from 281.ro open data (CC-BY 4.0) and ingest via /v1/parliament/members."""
    now = datetime.now(timezone.utc)
    all_members: list[dict[str, Any]] = []
    feeds_fetched = 0

    # Keep only the latest legislature record per normalized MP name so repeat runs are strictly idempotent.
    by_person: dict[str, dict[str, Any]] = {}
    for leg in legislatures:
        for chamber in CHAMBERS:
            url = f"{API_BASE}/{chamber}/{leg}.json"
            raw_bytes, _ = http.get_bytes(
                url, namespace="parliament_281", use_cache=False
            )
            assert raw_bytes is not None
            feeds_fetched += 1
            raw_items = json.loads(raw_bytes.decode("utf-8"))
            parsed = parse_281_members(raw_items, chamber=chamber, legislature=leg)
            for member in parsed:
                tokens = sorted(
                    {
                        strip_diacritics(tok).lower()
                        for tok in member["full_name"].replace("-", " ").split()
                        if tok
                    }
                )
                key = " ".join(tokens)
                by_person[key] = member
            logger.info(
                "Fetched 281.ro %s/%d: %d members", chamber, leg, len(parsed)
            )
    all_members = list(by_person.values())

    snapshot = cache_dir / "parsed" / f"parliament_281_{now.strftime('%Y%m%d')}.json"
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snapshot.write_text(
        json.dumps(all_members, ensure_ascii=False), encoding="utf-8"
    )

    res = api.upsert_parliament_members(now.isoformat(), all_members)
    return {
        "feeds_fetched": feeds_fetched,
        "members_parsed": len(all_members),
        **res,
    }
