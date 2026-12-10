from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
from typing import Any

from bs4 import BeautifulSoup

from scrapers.common.api_client import IngestApiClient
from scrapers.common.http_cache import CachedHttpClient
from scrapers.common.text import normalize_whitespace, strip_diacritics

logger = logging.getLogger("scrapers.parliament_281")

API_BASE = "https://281.ro/api"
SITE_BASE = "https://281.ro"
DEFAULT_LEGISLATURES = (2020, 2024)
ACTIVE_ATTENDANCE_LEGISLATURE = 2024
CHAMBERS = ("deputies", "senators")
CHAMBER_WEB_PATH = {
    "deputies": "deputati",
    "senators": "senatori",
}
# 281.ro updates weekly; cache per-MP /voturi/ pages for 72h so daily runs stay fast.
VOTES_CACHE_TTL_SECONDS = 3 * 86400

_HYPHEN_LOWER_RE = re.compile(r"(?<=-)([^\W\d_])")
_MAVERICK_RE = re.compile(
    r"a\s+votat\s+altfel\s+dec[aăâ]t\s+.+?\s+de\s+([\d.,]+)\s+ori\s+din\s+([\d.,]+)",
    re.IGNORECASE,
)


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


def _parse_ro_int(raw: str) -> int | None:
    """Parse Romanian formatted integers such as '1.751' or '1329'."""
    digits = re.sub(r"[^\d]", "", raw or "")
    if not digits:
        return None
    return int(digits)


def parse_281_votes_html(html: str) -> dict[str, Any]:
    """Extract aggregate roll-call vote and party-loyalty counts from a 281.ro /voturi/ page."""
    soup = BeautifulSoup(html, "lxml")
    article = soup.find("article") or soup

    votes_recorded: int | None = None
    votes_for: int | None = None
    votes_against: int | None = None
    votes_abstain: int | None = None

    for card in article.find_all("div", class_=lambda c: c and "border-2" in c and "p-3" in c):
        children = card.find_all("div", recursive=False)
        if len(children) < 2:
            continue
        raw_val = normalize_whitespace(children[0].get_text(" ", strip=True))
        raw_label = strip_diacritics(
            normalize_whitespace(children[1].get_text(" ", strip=True))
        ).upper()
        val = _parse_ro_int(raw_val)
        if val is None:
            continue
        if raw_label.startswith("VOTURI INREGISTRATE"):
            votes_recorded = val
        elif raw_label.startswith("PENTRU"):
            votes_for = val
        elif raw_label.startswith("CONTRA"):
            votes_against = val
        elif raw_label.startswith("ABTINERE"):
            votes_abstain = val

    result: dict[str, Any] = {}
    if votes_recorded is not None:
        result["votes_recorded"] = votes_recorded
    if votes_for is not None:
        result["votes_for"] = votes_for
    if votes_against is not None:
        result["votes_against"] = votes_against
    if votes_abstain is not None:
        result["votes_abstain"] = votes_abstain
    if (
        votes_recorded is not None
        and votes_for is not None
        and votes_against is not None
        and votes_abstain is not None
    ):
        result["votes_not_voted"] = max(
            0, votes_recorded - votes_for - votes_against - votes_abstain
        )

    article_text = normalize_whitespace(article.get_text(" ", strip=True))
    m_match = _MAVERICK_RE.search(article_text)
    if m_match:
        mav_votes = _parse_ro_int(m_match.group(1))
        mav_total = _parse_ro_int(m_match.group(2))
        if mav_votes is not None and mav_total is not None and mav_total > 0:
            mav_pct = round(min(100.0, 100.0 * mav_votes / mav_total), 2)
            result["maverick_votes"] = mav_votes
            result["maverick_total"] = mav_total
            result["maverick_pct"] = mav_pct
            result["loyalty_pct"] = round(max(0.0, 100.0 - mav_pct), 2)

    return result


def parse_281_members(
    raw_items: list[dict[str, Any]], chamber: str, legislature: int
) -> list[dict[str, Any]]:
    """Normalize static JSON records from 281.ro into /v1/parliament/members payloads."""
    members: list[dict[str, Any]] = []
    web_chamber = CHAMBER_WEB_PATH.get(chamber, chamber)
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
        profile_url = f"{SITE_BASE}/{web_chamber}/{legislature}/{slug}/" if slug else ""

        record: dict[str, Any] = {
            "chamber": chamber,
            "legislature": legislature,
            "full_name": full_name,
            "slug": slug,
            "party": normalize_whitespace(str(item.get("party") or "")),
            "county": normalize_whitespace(str(item.get("county") or "")),
            "source_url": str(item.get("sourceUrl") or "").strip(),
            "profile_url": profile_url,
            "photo_url": str(item.get("photoUrl") or "").strip(),
            "birth_date": str(item.get("birthDate") or "").strip(),
            "wealth_url": str(links.get("wealthDeclarations") or "").strip(),
            "committees": committees[:20],
        }

        # /api/senators/2024.json embeds official senat.ro plenary sitting attendance.
        stats = item.get("stats") if isinstance(item.get("stats"), dict) else {}
        att_present = stats.get("attendancePresent")
        att_total = stats.get("attendanceTotal")
        if (
            isinstance(att_present, (int, float))
            and isinstance(att_total, (int, float))
            and int(att_total) > 0
        ):
            present_i = int(att_present)
            total_i = int(att_total)
            record["attendance_present"] = present_i
            record["attendance_total"] = total_i
            record["attendance_pct"] = round(min(100.0, 100.0 * present_i / total_i), 2)
            record["attendance_unit"] = "sessions"

        members.append(record)
    return members


def apply_cdep_chamber_attendance(members: list[dict[str, Any]]) -> int:
    """Apply Option B (2008 Harta Politicii parity) chamber-wide attendance to 2024 deputies.

    Uses votes_recorded (all roll-call votes where the deputy's card was logged in the hall,
    including present-not-voted) divided by the maximum votes_recorded across the 2024 chamber.
    Returns max_chamber_votes (0 if no deputy vote counts were available).
    """
    deputies_2024 = [
        m
        for m in members
        if m.get("chamber") == "deputies"
        and m.get("legislature") == ACTIVE_ATTENDANCE_LEGISLATURE
        and isinstance(m.get("votes_recorded"), int)
        and m["votes_recorded"] > 0
    ]
    if not deputies_2024:
        return 0
    max_chamber_votes = max(m["votes_recorded"] for m in deputies_2024)
    for m in members:
        if (
            m.get("chamber") == "deputies"
            and m.get("legislature") == ACTIVE_ATTENDANCE_LEGISLATURE
            and isinstance(m.get("votes_recorded"), int)
        ):
            rec = m["votes_recorded"]
            m["attendance_present"] = rec
            m["attendance_total"] = max_chamber_votes
            m["attendance_pct"] = round(
                min(100.0, 100.0 * rec / max_chamber_votes), 2
            )
            m["attendance_unit"] = "votes"
    return max_chamber_votes


def run_parliament_281(
    http: CachedHttpClient,
    api: IngestApiClient,
    cache_dir: Path,
    legislatures: tuple[int, ...] = DEFAULT_LEGISLATURES,
    fetch_votes: bool = True,
) -> dict[str, Any]:
    """Fetch Romanian Parliament rosters and 2024–2028 vote/attendance stats from 281.ro."""
    now = datetime.now(timezone.utc)
    feeds_fetched = 0
    votes_pages_fetched = 0
    votes_pages_cached = 0
    votes_pages_failed = 0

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

    if fetch_votes:
        for member in all_members:
            if member.get("legislature") != ACTIVE_ATTENDANCE_LEGISLATURE:
                continue
            profile_url = member.get("profile_url") or ""
            if not profile_url:
                continue
            votes_url = f"{profile_url.rstrip('/')}/voturi/"
            try:
                html, from_cache = http.get_text(
                    votes_url,
                    namespace="parliament_281_votes",
                    use_cache=True,
                    allow_404=True,
                    max_age_seconds=VOTES_CACHE_TTL_SECONDS,
                )
            except Exception as exc:
                votes_pages_failed += 1
                logger.warning("Failed fetching %s: %s", votes_url, exc)
                continue
            if html is None:
                votes_pages_failed += 1
                continue
            if from_cache:
                votes_pages_cached += 1
            else:
                votes_pages_fetched += 1
            vote_stats = parse_281_votes_html(html)
            member.update(vote_stats)

        max_cdep_votes = apply_cdep_chamber_attendance(all_members)
        logger.info(
            "Enriched 2024 votes: fetched=%d cached=%d failed=%d max_cdep_votes=%d",
            votes_pages_fetched,
            votes_pages_cached,
            votes_pages_failed,
            max_cdep_votes,
        )

    # Remove internal-only helper keys before submitting to the Ingest API.
    payload_members = [
        {k: v for k, v in m.items() if k != "slug"} for m in all_members
    ]

    snapshot = cache_dir / "parsed" / f"parliament_281_{now.strftime('%Y%m%d')}.json"
    snapshot.parent.mkdir(parents=True, exist_ok=True)
    snapshot.write_text(
        json.dumps(payload_members, ensure_ascii=False), encoding="utf-8"
    )

    res = api.upsert_parliament_members(now.isoformat(), payload_members)
    return {
        "feeds_fetched": feeds_fetched,
        "members_parsed": len(payload_members),
        "votes_pages_fetched": votes_pages_fetched,
        "votes_pages_cached": votes_pages_cached,
        "votes_pages_failed": votes_pages_failed,
        **res,
    }
