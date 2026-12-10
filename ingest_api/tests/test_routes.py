from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.repository import RepositoryBundle
from app.repository.people import IndexedPerson, PeopleIndex
from app.schemas import (
    CabinetBatchRequest,
    CabinetBatchResponse,
    DeclarationsBatchRequest,
    DeclarationsBatchResponse,
    DeclarationsCursorResponse,
    NewsArticleIn,
    NewsBatchResponse,
    ParliamentBatchRequest,
    ParliamentBatchResponse,
)
from app.text import normalize_name_parts


class FakeDb:
    def ping(self) -> bool:
        return True


class FakeNewsRepo:
    def __init__(self) -> None:
        self.seen_links: set[str] = set()
        self.people_links: set[tuple[str, int]] = set()
        self.qualifiers: set[tuple[str, str]] = set()

    def upsert_batch(self, articles: list[NewsArticleIn]) -> NewsBatchResponse:
        inserted = existing = people_linked = qualifiers_added = 0
        for art in articles:
            if art.url in self.seen_links:
                existing += 1
            else:
                self.seen_links.add(art.url)
                inserted += 1
            for pid in set(art.person_ids):
                key = (art.url, pid)
                if key not in self.people_links:
                    self.people_links.add(key)
                    people_linked += 1
            for q in art.qualifiers:
                qkey = (art.url, q.name)
                if qkey not in self.qualifiers:
                    self.qualifiers.add(qkey)
                    qualifiers_added += 1
        return NewsBatchResponse(
            inserted=inserted,
            existing=existing,
            people_linked=people_linked,
            qualifiers_added=qualifiers_added,
        )


class FakeDeclarationsRepo:
    def __init__(self) -> None:
        self.seen: set[tuple[int, str]] = set()

    def get_cursor(self, source_prefix: str, check_urls=None) -> DeclarationsCursorResponse:
        return DeclarationsCursorResponse(
            source_prefix=source_prefix,
            max_session_id=9120,
            existing_urls=[u for u in (check_urls or []) if u.endswith("9120")],
        )

    def upsert_batch(self, req: DeclarationsBatchRequest) -> DeclarationsBatchResponse:
        inserted = skipped = 0
        for d in req.declarations:
            key = (d.person_id, f"{req.session_url}#{d.person_id}:{d.sequence}")
            if key in self.seen:
                skipped += 1
            else:
                self.seen.add(key)
                inserted += 1
        return DeclarationsBatchResponse(inserted=inserted, skipped=skipped)


class FakeCabinetRepo:
    def __init__(self) -> None:
        self.seen: set[tuple[str, str]] = set()

    def upsert_batch(self, req: CabinetBatchRequest, people_index: PeopleIndex) -> CabinetBatchResponse:
        inserted = updated = matched = 0
        for m in req.members:
            status, _ = people_index.resolve_one(m.name)
            if status == "match":
                matched += 1
            key = (m.name, m.title)
            if key in self.seen:
                updated += 1
            else:
                self.seen.add(key)
                inserted += 1
        return CabinetBatchResponse(inserted=inserted, updated=updated, matched_people=matched)


class FakeParliamentRepo:
    def __init__(self) -> None:
        self._next_id = 9000

    def upsert_batch(
        self, req: ParliamentBatchRequest, people_index: PeopleIndex
    ) -> ParliamentBatchResponse:
        created = matched = 0
        for m in req.members:
            st, _ = people_index.resolve_one(m.full_name)
            if st == "match":
                matched += 1
            else:
                self._next_id += 1
                people_index.add_person(self._next_id, m.full_name, m.full_name)
                created += 1
        return ParliamentBatchResponse(
            processed=len(req.members),
            people_created=created,
            people_matched=matched,
            people_ambiguous=0,
            facts_upserted=len(req.members) * 2,
            parties_created=0,
        )


def _make_client(token: str = "test-secret") -> TestClient:
    parts = normalize_name_parts("alexandru nazare")
    idx = PeopleIndex(
        [IndexedPerson(3200, " ".join(parts), "Alexandru Nazare", tuple(parts))]
    )
    repos = RepositoryBundle(
        db=FakeDb(),  # type: ignore[arg-type]
        people_index=idx,
        people_repo=None,  # type: ignore[arg-type]
        news_repo=FakeNewsRepo(),  # type: ignore[arg-type]
        declarations_repo=FakeDeclarationsRepo(),  # type: ignore[arg-type]
        cabinet_repo=FakeCabinetRepo(),  # type: ignore[arg-type]
        parliament_repo=FakeParliamentRepo(),  # type: ignore[arg-type]
    )
    settings = Settings("localhost", 3306, "u", "p", "db", token)
    app = create_app(settings=settings, repos=repos)
    return TestClient(app)


def test_health_is_unauthenticated():
    client = _make_client()
    r = client.get("/v1/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "people_indexed": 1}


def test_auth_required_and_fail_closed():
    client = _make_client("secret-123")
    assert client.post("/v1/people/resolve", json={"names": ["Alexandru Nazare"]}).status_code == 401
    assert (
        client.post(
            "/v1/people/resolve",
            headers={"Authorization": "Bearer wrong"},
            json={"names": ["Alexandru Nazare"]},
        ).status_code
        == 401
    )

    unconfigured = _make_client("")
    assert (
        unconfigured.post(
            "/v1/people/resolve",
            headers={"Authorization": "Bearer anything"},
            json={"names": ["Alexandru Nazare"]},
        ).status_code
        == 503
    )


def test_people_news_declarations_cabinet_roundtrip():
    client = _make_client("tok")
    hdr = {"Authorization": "Bearer tok"}

    r = client.post(
        "/v1/people/resolve",
        headers=hdr,
        json={"names": ["Alexandru Nazare", "Nobody Here"]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["matches"]["Alexandru Nazare"]["person_id"] == 3200
    assert body["unmatched"] == ["Nobody Here"]

    payload = {
        "articles": [
            {
                "source": "hotnews",
                "url": "https://hotnews.ro/article-1",
                "title": "Test știre",
                "published_at": datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc).isoformat(),
                "photo_url": "https://hotnews.ro/img.jpg",
                "person_ids": [3200],
                "qualifiers": [
                    {
                        "name": "Alexandru Nazare",
                        "person_id": 3200,
                        "qualifier": "ministrul finanțelor",
                    }
                ],
            }
        ]
    }
    r1 = client.post("/v1/news/articles", headers=hdr, json=payload)
    assert r1.status_code == 200
    assert r1.json() == {
        "inserted": 1,
        "existing": 0,
        "people_linked": 1,
        "qualifiers_added": 1,
    }
    # Idempotent retry
    r2 = client.post("/v1/news/articles", headers=hdr, json=payload)
    assert r2.status_code == 200
    assert r2.json() == {
        "inserted": 0,
        "existing": 1,
        "people_linked": 0,
        "qualifiers_added": 0,
    }

    rc = client.get(
        "/v1/declarations/cursor",
        headers=hdr,
        params={"source_prefix": "https://www.cdep.ro/pls/steno/", "check_url": ["https://www.cdep.ro/pls/steno/steno2015.stenograma?ids=9120"]},
    )
    assert rc.status_code == 200
    assert rc.json()["max_session_id"] == 9120

    rd = client.post(
        "/v1/declarations",
        headers=hdr,
        json={
            "session_url": "https://www.cdep.ro/pls/steno/steno2015.stenograma?ids=9121",
            "spoken_at": "2026-12-10T10:00:00Z",
            "declarations": [{"person_id": 3200, "sequence": 1, "html": "<p>Domnule președinte...</p>"}],
        },
    )
    assert rd.status_code == 200
    assert rd.json() == {"inserted": 1, "skipped": 0}

    rg = client.post(
        "/v1/cabinet/members",
        headers=hdr,
        json={
            "observed_at": "2026-12-10T05:00:00Z",
            "members": [
                {
                    "name": "Alexandru Nazare",
                    "title": "Ministrul finanțelor",
                    "url": "https://gov.ro/ro/guvernul/cabinetul-de-ministri/ministrul-finantelor",
                }
            ],
        },
    )
    assert rg.status_code == 200
    assert rg.json() == {"inserted": 1, "updated": 0, "matched_people": 1}

    rp = client.post(
        "/v1/parliament/members",
        headers=hdr,
        json={
            "observed_at": "2026-12-10T05:00:00Z",
            "members": [
                {
                    "chamber": "senators",
                    "legislature": 2024,
                    "full_name": "Mircea Abrudean",
                    "party": "PNL",
                    "county": "Cluj",
                    "attendance_present": 66,
                    "attendance_total": 86,
                    "attendance_pct": 76.74,
                    "attendance_unit": "sessions",
                    "votes_recorded": 775,
                    "votes_for": 743,
                    "votes_against": 32,
                    "votes_abstain": 0,
                    "votes_not_voted": 0,
                    "loyalty_pct": 100.0,
                    "maverick_pct": 0.0,
                    "maverick_votes": 0,
                    "maverick_total": 775,
                }
            ],
        },
    )
    assert rp.status_code == 200
    assert rp.json()["people_created"] == 1
    assert rp.json()["history_upserted"] == 0
    # Newly created MP must immediately resolve in /v1/people/resolve.
    r_after = client.post(
        "/v1/people/resolve",
        headers=hdr,
        json={"names": ["Mircea Abrudean"]},
    )
    assert r_after.status_code == 200
    assert "Mircea Abrudean" in r_after.json()["matches"]
