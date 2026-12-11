from pathlib import Path
import json

from PIL import Image
import responses

from scrapers.common.api_client import IngestApiClient
from scrapers.common.http_cache import CachedHttpClient
from scrapers.gov_cabinet.scraper import CABINET_URL, parse_cabinet_html, run_gov_cabinet
from scrapers.news.rss_base import run_rss_source
from scrapers.news.sources import NEWS_SOURCES
from scrapers.parliament_281.scraper import (
    API_BASE,
    apply_cdep_chamber_attendance,
    normalize_281_full_name,
    parse_281_members,
    parse_281_votes_html,
    run_parliament_281,
)
from scrapers.thumbs.generate import generate_thumbnails

FIXTURES = Path(__file__).parent / "fixtures"
API_URL = "http://ingest-api.test"


@responses.activate
def test_hotnews_fetch_cache_resolve_ingest(tmp_path: Path):
    responses.add(
        responses.GET,
        NEWS_SOURCES["hotnews"].feed_url,
        body=(FIXTURES / "hotnews_rss.xml").read_bytes(),
        status=200,
    )
    responses.add(
        responses.GET,
        "https://hotnews.ro/sample-article-1",
        body=(FIXTURES / "hotnews_article.html").read_bytes(),
        status=200,
    )
    responses.add(
        responses.POST,
        f"{API_URL}/v1/people/resolve",
        json={
            "matches": {
                "Alexandru Nazare": {
                    "person_id": 3200,
                    "display_name": "Alexandru Nazare",
                    "canonical_name": "alexandru nazare",
                },
                "Kelemen Hunor": {
                    "person_id": 379,
                    "display_name": "Hunor Kelemen",
                    "canonical_name": "hunor kelemen",
                },
            },
            "ambiguous": [],
            "unmatched": [],
        },
        status=200,
    )
    responses.add(
        responses.POST,
        f"{API_URL}/v1/news/articles",
        json={"inserted": 1, "existing": 0, "people_linked": 2, "qualifiers_added": 2},
        status=200,
    )

    http = CachedHttpClient(cache_dir=tmp_path, user_agent="test", delay_seconds=0)
    api = IngestApiClient(base_url=API_URL, token="secret", dry_run=False)

    res = run_rss_source(NEWS_SOURCES["hotnews"], http=http, api=api, cache_dir=tmp_path)
    assert res["feed_items"] == 1
    assert res["html_fetched"] == 1
    assert res["cache_hits"] == 0
    assert res["inserted"] == 1
    assert res["people_linked"] == 2

    # Verify the payload posted to the Ingest API has exact expected schema.
    post_call = [c for c in responses.calls if c.request.url.endswith("/v1/news/articles")][0]
    sent = json.loads(post_call.request.body)
    art = sent["articles"][0]
    assert art["source"] == "hotnews"
    assert art["photo_url"] == "https://hotnews.ro/wp-content/uploads/2026/12/nazare.jpg"
    assert art["person_ids"] == [379, 3200]
    assert "Alexandru Nazare" in art["body_text"]
    assert "Citește și" not in art["body_text"]
    assert post_call.request.headers["Authorization"] == "Bearer secret"

    # Second run must hit HTML disk cache (0 network fetches for article HTML).
    res2 = run_rss_source(NEWS_SOURCES["hotnews"], http=http, api=api, cache_dir=tmp_path)
    assert res2["html_fetched"] == 0
    assert res2["cache_hits"] == 1


@responses.activate
def test_mediafax_uses_rss_content_encoded_without_html_fetch(tmp_path: Path):
    responses.add(
        responses.GET,
        NEWS_SOURCES["mediafax"].feed_url,
        body=(FIXTURES / "mediafax_rss.xml").read_bytes(),
        status=200,
    )
    responses.add(
        responses.POST,
        f"{API_URL}/v1/people/resolve",
        json={
            "matches": {
                "Alexandru Nazare": {
                    "person_id": 3200,
                    "display_name": "Alexandru Nazare",
                    "canonical_name": "alexandru nazare",
                }
            },
            "ambiguous": [],
            "unmatched": [],
        },
        status=200,
    )
    responses.add(
        responses.POST,
        f"{API_URL}/v1/news/articles",
        json={"inserted": 1, "existing": 0, "people_linked": 1, "qualifiers_added": 1},
        status=200,
    )

    http = CachedHttpClient(cache_dir=tmp_path, user_agent="test", delay_seconds=0)
    api = IngestApiClient(base_url=API_URL, token="secret", dry_run=False)
    res = run_rss_source(NEWS_SOURCES["mediafax"], http=http, api=api, cache_dir=tmp_path)
    assert res["html_fetched"] == 0
    assert res["inserted"] == 1


@responses.activate
def test_gov_cabinet_parser_and_runner(tmp_path: Path):
    html = (FIXTURES / "gov_cabinet.html").read_text("utf-8")
    members = parse_cabinet_html(html)
    assert len(members) == 2
    assert members[0]["name"] == "Luca-Alexandru Niculescu"
    assert members[0]["title"] == "Prim-ministru"
    assert members[1]["name"] == "Alexandru Nazare"
    assert members[1]["title"] == "Ministrul finanțelor"

    responses.add(responses.GET, CABINET_URL, body=html, status=200)
    responses.add(
        responses.POST,
        f"{API_URL}/v1/cabinet/members",
        json={"inserted": 2, "updated": 0, "matched_people": 1},
        status=200,
    )
    http = CachedHttpClient(cache_dir=tmp_path, user_agent="test", delay_seconds=0)
    api = IngestApiClient(base_url=API_URL, token="secret", dry_run=False)
    res = run_gov_cabinet(http=http, api=api, cache_dir=tmp_path)
    assert res["members_parsed"] == 2
    assert res["inserted"] == 2


@responses.activate
def test_parliament_281_parser_and_runner(tmp_path: Path):
    dep_bytes = (FIXTURES / "parliament_281_deputies.json").read_bytes()
    sen_bytes = (FIXTURES / "parliament_281_senators.json").read_bytes()
    dep_votes_html = (FIXTURES / "parliament_281_deputy_votes.html").read_text("utf-8")
    sen_votes_html = (FIXTURES / "parliament_281_senator_votes.html").read_text("utf-8")

    parsed_deps = parse_281_members(json.loads(dep_bytes), chamber="deputies", legislature=2024)
    assert len(parsed_deps) == 1
    assert parsed_deps[0]["full_name"] == "Mirela Elena Adomnicăi"
    assert parsed_deps[0]["party"] == "PSD"
    assert parsed_deps[0]["profile_url"] == "https://281.ro/deputati/2024/adomnicai-mirela-elena/"
    assert parsed_deps[0]["committees"] == ["Comisia pentru muncă și protecție socială (secretar)"]

    parsed_sens = parse_281_members(json.loads(sen_bytes), chamber="senators", legislature=2024)
    assert len(parsed_sens) == 1
    assert parsed_sens[0]["profile_url"] == "https://281.ro/senatori/2024/mircea-abrudean/"
    assert parsed_sens[0]["attendance_present"] == 66
    assert parsed_sens[0]["attendance_total"] == 86
    assert parsed_sens[0]["attendance_pct"] == 76.74
    assert parsed_sens[0]["attendance_unit"] == "sessions"

    dep_v = parse_281_votes_html(dep_votes_html)
    assert dep_v == {
        "votes_recorded": 1751,
        "votes_for": 1329,
        "votes_against": 320,
        "votes_abstain": 35,
        "votes_not_voted": 67,
        "maverick_votes": 13,
        "maverick_total": 1684,
        "maverick_pct": 0.77,
        "loyalty_pct": 99.23,
    }
    sen_v = parse_281_votes_html(sen_votes_html)
    assert sen_v == {
        "votes_recorded": 775,
        "votes_for": 743,
        "votes_against": 32,
        "votes_abstain": 0,
        "votes_not_voted": 0,
        "maverick_votes": 0,
        "maverick_total": 775,
        "maverick_pct": 0.0,
        "loyalty_pct": 100.0,
    }

    # Verify Option B chamber-wide attendance for CDEP.
    sample_deps = [
        {"chamber": "deputies", "legislature": 2024, "votes_recorded": 1800},
        {"chamber": "deputies", "legislature": 2024, "votes_recorded": 900},
    ]
    assert apply_cdep_chamber_attendance(sample_deps) == 1800
    assert sample_deps[0]["attendance_pct"] == 100.0
    assert sample_deps[1]["attendance_pct"] == 50.0
    assert sample_deps[1]["attendance_present"] == 900
    assert sample_deps[1]["attendance_total"] == 1800
    assert sample_deps[1]["attendance_unit"] == "votes"

    assert normalize_281_full_name("Simion George-Nicolae", "deputies") == "George-Nicolae Simion"
    assert normalize_281_full_name("Vicol-Ciorbă Laura-Cătălina", "deputies") == "Laura-Cătălina Vicol-Ciorbă"
    assert normalize_281_full_name("Macovei Ilie Simona-Elena", "deputies") == "Simona-Elena Macovei Ilie"
    assert normalize_281_full_name("Iulian-alexandru Muraru", "senators") == "Iulian-Alexandru Muraru"
    assert normalize_281_full_name("Mircea Abrudean", "senators") == "Mircea Abrudean"

    responses.add(responses.GET, f"{API_BASE}/deputies/2024.json", body=dep_bytes, status=200)
    responses.add(responses.GET, f"{API_BASE}/senators/2024.json", body=sen_bytes, status=200)
    responses.add(
        responses.GET,
        "https://281.ro/deputati/2024/adomnicai-mirela-elena/voturi/",
        body=dep_votes_html,
        status=200,
    )
    responses.add(
        responses.GET,
        "https://281.ro/senatori/2024/mircea-abrudean/voturi/",
        body=sen_votes_html,
        status=200,
    )
    responses.add(
        responses.POST,
        f"{API_URL}/v1/parliament/members",
        json={
            "processed": 2,
            "people_created": 2,
            "people_matched": 0,
            "people_ambiguous": 0,
            "facts_upserted": 20,
            "parties_created": 0,
        },
        status=200,
    )
    http = CachedHttpClient(cache_dir=tmp_path, user_agent="test", delay_seconds=0)
    api = IngestApiClient(base_url=API_URL, token="secret", dry_run=False)
    res = run_parliament_281(http=http, api=api, cache_dir=tmp_path, legislatures=(2024,))
    assert res["feeds_fetched"] == 2
    assert res["members_parsed"] == 2
    assert res["votes_pages_fetched"] == 2
    assert res["votes_pages_cached"] == 0
    assert res["people_created"] == 2

    post_call = [c for c in responses.calls if c.request.url.endswith("/v1/parliament/members")][0]
    sent_by_chamber = {m["chamber"]: m for m in json.loads(post_call.request.body)["members"]}
    assert "slug" not in sent_by_chamber["deputies"]
    assert sent_by_chamber["deputies"]["attendance_pct"] == 100.0
    assert sent_by_chamber["deputies"]["attendance_present"] == 1751
    assert sent_by_chamber["deputies"]["attendance_total"] == 1751
    assert sent_by_chamber["deputies"]["attendance_unit"] == "votes"
    assert sent_by_chamber["senators"]["attendance_pct"] == 76.74
    assert sent_by_chamber["senators"]["attendance_unit"] == "sessions"
    assert sent_by_chamber["senators"]["votes_recorded"] == 775

    # Second run hits the 72h /voturi/ cache with 0 extra vote page network fetches.
    res2 = run_parliament_281(http=http, api=api, cache_dir=tmp_path, legislatures=(2024,))
    assert res2["votes_pages_fetched"] == 0
    assert res2["votes_pages_cached"] == 2


def test_thumbs_generator(tmp_path: Path):
    people_dir = tmp_path / "people"
    people_dir.mkdir()
    Image.new("RGB", (300, 400), color="blue").save(people_dir / "3200.jpg")

    res = generate_thumbnails(tmp_path)
    assert res == {"scanned": 1, "tiny_created": 1, "medium_created": 1, "errors": 0}
    with Image.open(tmp_path / "people_tiny" / "3200.jpg") as im:
        assert im.size == (22, 30)
    with Image.open(tmp_path / "people_medium" / "3200.jpg") as im:
        assert im.size == (100, 100)

    # Second pass skips existing files.
    res2 = generate_thumbnails(tmp_path)
    assert res2 == {"scanned": 1, "tiny_created": 0, "medium_created": 0, "errors": 0}
