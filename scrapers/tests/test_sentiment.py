import json

import responses

from scrapers.common.api_client import IngestApiClient
from scrapers.news.sentiment import JevSentimentClient, run_news_sentiment

API_URL = "http://ingest-api.test"
JEV_URL = "https://api.typesafe.ai/v1/systemone"


@responses.activate
def test_jev_sentiment_pipeline_single_call_for_multiple_politicians():
    responses.add(
        responses.GET,
        f"{API_URL}/v1/news/sentiment/pending",
        json={
            "articles": [
                {
                    "article_id": 501,
                    "source": "hotnews",
                    "url": "https://hotnews.ro/art-501",
                    "title": "DNA a deschis dosar penal lui Ion Popescu; Alexandru Nazare laudat de Comisia Europeana",
                    "published_at": 1796900000,
                    "body_text": (
                        "Procurorii DNA au deschis un dosar penal pe numele deputatului Ion Popescu. "
                        "In acelasi timp, Comisia Europeana a salutat reformele fiscale propuse de Alexandru Nazare."
                    ),
                    "people": [
                        {"person_id": 10, "display_name": "Ion Popescu"},
                        {"person_id": 3200, "display_name": "Alexandru Nazare"},
                    ],
                }
            ]
        },
        status=200,
    )
    responses.add(
        responses.POST,
        JEV_URL,
        json={
            "model": "jev-1.14.0",
            "answers": {
                "p_10": {
                    "type": "choice",
                    "choice": "unfavorable",
                    "probabilities": {
                        "favorable": 0.01,
                        "neutral": 0.05,
                        "unfavorable": 0.94,
                    },
                    "confidence": 0.96,
                },
                "p_3200": {
                    "type": "choice",
                    "choice": "favorable",
                    "probabilities": {
                        "favorable": 0.89,
                        "neutral": 0.09,
                        "unfavorable": 0.02,
                    },
                    "confidence": 0.91,
                },
            },
            "usage": {"input_tokens": 820, "output_tokens": 0},
        },
        status=200,
    )
    responses.add(
        responses.POST,
        f"{API_URL}/v1/news/sentiment",
        json={"upserted": 2},
        status=200,
    )

    api = IngestApiClient(base_url=API_URL, token="secret", dry_run=False)
    jev = JevSentimentClient(api_key="ts-test-key", api_url=JEV_URL, model="jev-latest")

    res = run_news_sentiment(api=api, jev=jev, limit=25, collect_samples=True)
    assert res["pending_articles"] == 1
    assert res["articles_classified"] == 1
    assert res["mentions_classified"] == 2
    assert res["favorable"] == 1
    assert res["neutral"] == 0
    assert res["unfavorable"] == 1
    assert res["input_tokens"] == 820
    assert res["upserted"] == 2
    assert res["errors"] == 0
    assert len(res["samples"]) == 1

    # Verify exactly one JEV API call evaluated both politicians in parallel.
    jev_calls = [c for c in responses.calls if c.request.url == JEV_URL]
    assert len(jev_calls) == 1
    assert jev_calls[0].request.headers["Authorization"] == "Bearer ts-test-key"
    jev_req = json.loads(jev_calls[0].request.body)
    assert jev_req["model"] == "jev-latest"
    assert set(jev_req["questions"].keys()) == {"p_10", "p_3200"}
    assert jev_req["questions"]["p_10"]["type"] == "choice"

    # Verify payload posted back to Ingest API.
    sent_calls = [c for c in responses.calls if c.request.url.endswith("/v1/news/sentiment")]
    assert len(sent_calls) == 1
    posted_items = json.loads(sent_calls[0].request.body)["items"]
    by_pid = {it["person_id"]: it for it in posted_items}
    assert by_pid[10]["sentiment"] == "unfavorable"
    assert by_pid[10]["confidence"] == 0.96
    assert by_pid[10]["model"] == "jev-1.14.0"
    assert by_pid[3200]["sentiment"] == "favorable"
    assert by_pid[3200]["prob_favorable"] == 0.89


@responses.activate
def test_jev_sentiment_chunks_large_politician_lists_and_falls_back_confidence():
    people = [{"person_id": i, "display_name": f"Politician {i}"} for i in range(1, 6)]

    def _callback(request):
        body = json.loads(request.body)
        answers = {}
        for key in body["questions"]:
            answers[key] = {
                "type": "choice",
                "choice": "neutral",
                "probabilities": {"favorable": 0.1, "neutral": 0.8, "unfavorable": 0.1},
                # Omit explicit confidence to verify probability fallback.
            }
        return (200, {}, json.dumps({"model": "jev-1.14.0", "answers": answers, "usage": {"input_tokens": 100}}))

    responses.add_callback(responses.POST, JEV_URL, callback=_callback)

    jev = JevSentimentClient(
        api_key="ts-key",
        api_url=JEV_URL,
        max_questions_per_call=2,
    )
    decisions, tokens = jev.classify_article(
        title="Sedinta coalitiei",
        source="mediafax",
        body_text="Au participat mai multi lideri.",
        people=people,
    )
    assert len(decisions) == 5
    assert tokens == 300  # 3 chunks of size 2, 2, 1
    assert all(d.sentiment == "neutral" and d.confidence == 0.8 for d in decisions)
