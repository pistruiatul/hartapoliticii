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
    normalize_281_full_name,
    parse_281_members,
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
    raw_bytes = (FIXTURES / "parliament_281_deputies.json").read_bytes()
    parsed = parse_281_members(json.loads(raw_bytes), chamber="deputies", legislature=2024)
    assert len(parsed) == 1
    assert parsed[0]["full_name"] == "Mirela Elena Adomnicăi"
    assert parsed[0]["party"] == "PSD"
    assert parsed[0]["profile_url"] == "https://281.ro/deputies/2024/adomnicai-mirela-elena"
    assert parsed[0]["committees"] == ["Comisia pentru muncă și protecție socială (secretar)"]

    assert normalize_281_full_name("Simion George-Nicolae", "deputies") == "George-Nicolae Simion"
    assert normalize_281_full_name("Vicol-Ciorbă Laura-Cătălina", "deputies") == "Laura-Cătălina Vicol-Ciorbă"
    assert normalize_281_full_name("Macovei Ilie Simona-Elena", "deputies") == "Simona-Elena Macovei Ilie"
    assert normalize_281_full_name("Iulian-alexandru Muraru", "senators") == "Iulian-Alexandru Muraru"
    assert normalize_281_full_name("Mircea Abrudean", "senators") == "Mircea Abrudean"

    responses.add(responses.GET, f"{API_BASE}/deputies/2024.json", body=raw_bytes, status=200)
    responses.add(responses.GET, f"{API_BASE}/senators/2024.json", body=b"[]", status=200)
    responses.add(
        responses.POST,
        f"{API_URL}/v1/parliament/members",
        json={
            "processed": 1,
            "people_created": 1,
            "people_matched": 0,
            "people_ambiguous": 0,
            "facts_upserted": 8,
            "parties_created": 0,
        },
        status=200,
    )
    http = CachedHttpClient(cache_dir=tmp_path, user_agent="test", delay_seconds=0)
    api = IngestApiClient(base_url=API_URL, token="secret", dry_run=False)
    res = run_parliament_281(http=http, api=api, cache_dir=tmp_path, legislatures=(2024,))
    assert res["feeds_fetched"] == 2
    assert res["members_parsed"] == 1
    assert res["people_created"] == 1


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
