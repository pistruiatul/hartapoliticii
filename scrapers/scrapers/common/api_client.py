import logging
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger("scrapers.api")


class IngestApiClient:
    """Typed HTTP+JSON client for the internal Harta Politicii Ingest API (/v1/*)."""

    def __init__(
        self,
        base_url: str,
        token: str,
        dry_run: bool = False,
        timeout_seconds: int = 20,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._dry_run = dry_run
        self._timeout = timeout_seconds
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )
        retry = Retry(
            total=3,
            backoff_factor=0.5,
            status_forcelist=(502, 503, 504),
            allowed_methods=("GET", "POST"),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self._session.mount("http://", adapter)
        self._session.mount("https://", adapter)

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    def health(self) -> dict[str, Any]:
        resp = self._session.get(
            f"{self._base_url}/v1/health", timeout=self._timeout
        )
        resp.raise_for_status()
        return resp.json()

    def resolve_people(self, names: list[str]) -> dict[str, int]:
        """Resolve candidate names via POST /v1/people/resolve. Returns {name: person_id}."""
        unique = sorted({n.strip() for n in names if n and n.strip()})
        if not unique:
            return {}
        resolved: dict[str, int] = {}
        # Chunk at 1000 names per request (API limit is 2000).
        for idx in range(0, len(unique), 1000):
            chunk = unique[idx : idx + 1000]
            resp = self._session.post(
                f"{self._base_url}/v1/people/resolve",
                json={"names": chunk},
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()
            for name, match in data.get("matches", {}).items():
                resolved[name] = int(match["person_id"])
        return resolved

    def upsert_news_articles(self, articles: list[dict[str, Any]]) -> dict[str, int]:
        if not articles:
            return {
                "inserted": 0,
                "existing": 0,
                "people_linked": 0,
                "qualifiers_added": 0,
                "texts_saved": 0,
            }
        if self._dry_run:
            logger.info("[dry-run] Would POST %d articles to /v1/news/articles", len(articles))
            return {
                "inserted": 0,
                "existing": 0,
                "people_linked": 0,
                "qualifiers_added": 0,
                "texts_saved": 0,
                "would_submit": len(articles),
            }
        totals = {
            "inserted": 0,
            "existing": 0,
            "people_linked": 0,
            "qualifiers_added": 0,
            "texts_saved": 0,
        }
        for idx in range(0, len(articles), 100):
            chunk = articles[idx : idx + 100]
            resp = self._session.post(
                f"{self._base_url}/v1/news/articles",
                json={"articles": chunk},
                timeout=max(self._timeout, 45),
            )
            resp.raise_for_status()
            body = resp.json()
            for k in totals:
                totals[k] += int(body.get(k, 0))
        return totals

    def get_pending_news_sentiment(
        self,
        limit: int = 50,
        rubric_version: str = "v1",
        reclassify: bool = False,
        since_days: int = 30,
    ) -> list[dict[str, Any]]:
        resp = self._session.get(
            f"{self._base_url}/v1/news/sentiment/pending",
            params={
                "limit": limit,
                "rubric_version": rubric_version,
                "reclassify": "true" if reclassify else "false",
                "since_days": since_days,
            },
            timeout=max(self._timeout, 30),
        )
        resp.raise_for_status()
        return list(resp.json().get("articles", []))

    def upsert_news_sentiment(self, items: list[dict[str, Any]]) -> dict[str, int]:
        if not items:
            return {"upserted": 0}
        if self._dry_run:
            logger.info(
                "[dry-run] Would POST %d sentiment judgments to /v1/news/sentiment",
                len(items),
            )
            return {"upserted": 0, "would_submit": len(items)}
        upserted = 0
        for idx in range(0, len(items), 200):
            chunk = items[idx : idx + 200]
            resp = self._session.post(
                f"{self._base_url}/v1/news/sentiment",
                json={"items": chunk},
                timeout=self._timeout,
            )
            resp.raise_for_status()
            upserted += int(resp.json().get("upserted", 0))
        return {"upserted": upserted}

    def get_declarations_cursor(
        self, source_prefix: str, check_urls: list[str] | None = None
    ) -> dict[str, Any]:
        params: list[tuple[str, str]] = [("source_prefix", source_prefix)]
        for url in check_urls or []:
            params.append(("check_url", url))
        resp = self._session.get(
            f"{self._base_url}/v1/declarations/cursor",
            params=params,
            timeout=self._timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def upsert_declarations(
        self,
        session_url: str,
        spoken_at_iso: str,
        declarations: list[dict[str, Any]],
    ) -> dict[str, int]:
        if not declarations:
            return {"inserted": 0, "skipped": 0}
        if self._dry_run:
            logger.info(
                "[dry-run] Would POST %d declarations for %s",
                len(declarations),
                session_url,
            )
            return {"inserted": 0, "skipped": 0, "would_submit": len(declarations)}
        resp = self._session.post(
            f"{self._base_url}/v1/declarations",
            json={
                "session_url": session_url,
                "spoken_at": spoken_at_iso,
                "declarations": declarations,
            },
            timeout=self._timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def upsert_cabinet_members(
        self, observed_at_iso: str, members: list[dict[str, str]]
    ) -> dict[str, int]:
        if not members:
            return {"inserted": 0, "updated": 0, "matched_people": 0}
        if self._dry_run:
            logger.info(
                "[dry-run] Would POST %d cabinet members to /v1/cabinet/members",
                len(members),
            )
            return {
                "inserted": 0,
                "updated": 0,
                "matched_people": 0,
                "would_submit": len(members),
            }
        resp = self._session.post(
            f"{self._base_url}/v1/cabinet/members",
            json={"observed_at": observed_at_iso, "members": members},
            timeout=self._timeout,
        )
        resp.raise_for_status()
        return resp.json()

    def upsert_parliament_members(
        self, observed_at_iso: str, members: list[dict[str, Any]]
    ) -> dict[str, int]:
        if not members:
            return {
                "processed": 0,
                "people_created": 0,
                "people_matched": 0,
                "people_ambiguous": 0,
                "facts_upserted": 0,
                "parties_created": 0,
                "history_upserted": 0,
            }
        if self._dry_run:
            logger.info(
                "[dry-run] Would POST %d parliament members to /v1/parliament/members",
                len(members),
            )
            return {
                "processed": 0,
                "people_created": 0,
                "people_matched": 0,
                "people_ambiguous": 0,
                "facts_upserted": 0,
                "parties_created": 0,
                "history_upserted": 0,
                "would_submit": len(members),
            }
        totals = {
            "processed": 0,
            "people_created": 0,
            "people_matched": 0,
            "people_ambiguous": 0,
            "facts_upserted": 0,
            "parties_created": 0,
            "history_upserted": 0,
        }
        for idx in range(0, len(members), 250):
            chunk = members[idx : idx + 250]
            resp = self._session.post(
                f"{self._base_url}/v1/parliament/members",
                json={"observed_at": observed_at_iso, "members": chunk},
                timeout=max(self._timeout, 60),
            )
            resp.raise_for_status()
            body = resp.json()
            for k in totals:
                totals[k] += int(body.get(k, 0))
        return totals
