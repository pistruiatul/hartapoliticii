from dataclasses import dataclass
import logging
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from scrapers.common.api_client import IngestApiClient

logger = logging.getLogger("scrapers.sentiment")

DEFAULT_RUBRIC_VERSION = "v1"
DEFAULT_MAX_BODY_CHARS = 24000
DEFAULT_MAX_QUESTIONS_PER_CALL = 20
VALID_SENTIMENTS = frozenset({"favorable", "neutral", "unfavorable"})


@dataclass(frozen=True)
class SentimentDecision:
    person_id: int
    display_name: str
    sentiment: str
    confidence: float
    prob_favorable: float
    prob_neutral: float
    prob_unfavorable: float
    model: str


def build_politician_question(display_name: str) -> dict[str, Any]:
    """Build a JEV Choice question evaluating article favorability for one Romanian politician."""
    return {
        "type": "choice",
        "instructions": (
            f"Evaluate how favorably or unfavorably this Romanian political news article "
            f"portrays the politician '{display_name}' (including surname-only or office/role "
            f"references to them). Judge strictly the impact on {display_name}'s public image — "
            f"not the overall mood of the news topic or other politicians mentioned. Weight the "
            f"headline and opening paragraphs strongly. Routine partisan attacks made BY "
            f"{display_name} against political rivals are neutral for {display_name}. Factual "
            f"reporting of policy announcements or proposals is neutral unless the article "
            f"emphasizes backlash, failure, or broken promises."
        ),
        "criteria": {
            "favorable": (
                f"Portrays {display_name} positively or strengthens their public standing: "
                f"concrete achievements, competence, policy wins, successful initiatives, "
                f"endorsements, rising polls, praise from credible actors, acquittal or "
                f"vindication, or clearly sympathetic framing."
            ),
            "neutral": (
                f"Routine, procedural, factual, or balanced coverage: attending meetings, "
                f"making standard statements or policy proposals without negative framing, "
                f"routine partisan attacks made by {display_name} against rivals, brief or "
                f"passing background mentions, or balanced coverage where neither positive "
                f"nor negative framing clearly dominates."
            ),
            "unfavorable": (
                f"Portrays {display_name} negatively or harms their public standing: "
                f"corruption, DNA/ANI/legal investigations, scandals, incompetence, policy "
                f"failures, resignations or dismissals, hypocrisy, gaffes, falling polls, "
                f"public backlash, or central/substantive criticism or accusations directed "
                f"at {display_name} (not a minor throwaway remark)."
            ),
        },
    }


class JevSentimentClient:
    """Minimal HTTP client for TypeSafe AI JEV System One (/v1/systemone)."""

    def __init__(
        self,
        api_key: str,
        api_url: str = "https://api.typesafe.ai/v1/systemone",
        model: str = "jev-latest",
        timeout_seconds: int = 30,
        max_body_chars: int = DEFAULT_MAX_BODY_CHARS,
        max_questions_per_call: int = DEFAULT_MAX_QUESTIONS_PER_CALL,
    ) -> None:
        if not api_key:
            raise ValueError("TYPESAFE_API_KEY is required for JevSentimentClient")
        self._api_url = api_url
        self._model = model
        self._timeout = timeout_seconds
        self._max_body_chars = max_body_chars
        self._max_questions_per_call = max_questions_per_call
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )
        retry = Retry(
            total=3,
            backoff_factor=1.0,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("POST",),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self._session.mount("http://", adapter)
        self._session.mount("https://", adapter)

    def classify_article(
        self,
        title: str,
        source: str,
        body_text: str,
        people: list[dict[str, Any]],
    ) -> tuple[list[SentimentDecision], int]:
        """Classify favorability for all mentioned politicians in one article.

        Returns (decisions, total_input_tokens).
        """
        valid_people = [
            p
            for p in people
            if int(p.get("person_id", 0)) > 0 and str(p.get("display_name", "")).strip()
        ]
        if not valid_people:
            return [], 0

        state = {
            "source": source,
            "title": title,
            "body": body_text[: self._max_body_chars],
        }

        decisions: list[SentimentDecision] = []
        total_input_tokens = 0

        for idx in range(0, len(valid_people), self._max_questions_per_call):
            chunk = valid_people[idx : idx + self._max_questions_per_call]
            key_to_person: dict[str, tuple[int, str]] = {}
            questions: dict[str, Any] = {}
            for p in chunk:
                pid = int(p["person_id"])
                name = str(p["display_name"]).strip()
                qkey = f"p_{pid}"
                key_to_person[qkey] = (pid, name)
                questions[qkey] = build_politician_question(name)

            resp = self._session.post(
                self._api_url,
                json={
                    "model": self._model,
                    "state": state,
                    "questions": questions,
                },
                timeout=self._timeout,
            )
            resp.raise_for_status()
            data = resp.json()

            resolved_model = str(data.get("model") or self._model)
            usage = data.get("usage") or {}
            total_input_tokens += int(usage.get("input_tokens") or 0)

            answers = data.get("answers") or {}
            for qkey, (pid, name) in key_to_person.items():
                ans = answers.get(qkey)
                if not isinstance(ans, dict):
                    logger.warning("Missing JEV answer for key %s (%s)", qkey, name)
                    continue
                choice = str(ans.get("choice") or "").strip().lower()
                if choice not in VALID_SENTIMENTS:
                    logger.warning(
                        "Unexpected JEV choice %r for key %s (%s)", choice, qkey, name
                    )
                    continue
                probs = ans.get("probabilities") or {}
                p_fav = _clamp_prob(probs.get("favorable", 0.0))
                p_neu = _clamp_prob(probs.get("neutral", 0.0))
                p_unfav = _clamp_prob(probs.get("unfavorable", 0.0))
                raw_conf = ans.get("confidence")
                if raw_conf is None:
                    raw_conf = probs.get(choice, 0.0)
                conf = _clamp_prob(raw_conf)

                decisions.append(
                    SentimentDecision(
                        person_id=pid,
                        display_name=name,
                        sentiment=choice,
                        confidence=conf,
                        prob_favorable=p_fav,
                        prob_neutral=p_neu,
                        prob_unfavorable=p_unfav,
                        model=resolved_model,
                    )
                )

        return decisions, total_input_tokens


def _clamp_prob(val: Any) -> float:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return 0.0
    if f < 0.0:
        return 0.0
    if f > 1.0:
        return 1.0
    return round(f, 6)


def run_news_sentiment(
    api: IngestApiClient,
    jev: JevSentimentClient,
    limit: int = 100,
    rubric_version: str = DEFAULT_RUBRIC_VERSION,
    reclassify: bool = False,
    since_days: int = 30,
    collect_samples: bool = False,
) -> dict[str, Any]:
    """Fetch pending articles from Ingest API, classify with JEV, and persist judgments."""
    pending = api.get_pending_news_sentiment(
        limit=limit,
        rubric_version=rubric_version,
        reclassify=reclassify,
        since_days=since_days,
    )

    articles_classified = 0
    mentions_classified = 0
    errors = 0
    input_tokens = 0
    counts = {"favorable": 0, "neutral": 0, "unfavorable": 0}
    payload_items: list[dict[str, Any]] = []
    samples: list[dict[str, Any]] = []

    for art in pending:
        aid = int(art["article_id"])
        title = str(art.get("title") or "")
        source = str(art.get("source") or "")
        body_text = str(art.get("body_text") or "")
        people = list(art.get("people") or [])
        if not body_text or not people:
            continue

        try:
            decisions, tokens = jev.classify_article(
                title=title,
                source=source,
                body_text=body_text,
                people=people,
            )
            input_tokens += tokens
        except Exception as exc:
            errors += 1
            logger.warning(
                "JEV sentiment classification failed for article %d (%s): %s",
                aid,
                title[:80],
                exc,
            )
            continue

        if not decisions:
            continue

        articles_classified += 1
        article_sample_mentions: list[dict[str, Any]] = []
        for dec in decisions:
            mentions_classified += 1
            counts[dec.sentiment] += 1
            payload_items.append(
                {
                    "article_id": aid,
                    "person_id": dec.person_id,
                    "sentiment": dec.sentiment,
                    "confidence": dec.confidence,
                    "prob_favorable": dec.prob_favorable,
                    "prob_neutral": dec.prob_neutral,
                    "prob_unfavorable": dec.prob_unfavorable,
                    "model": dec.model,
                    "rubric_version": rubric_version,
                }
            )
            if collect_samples:
                article_sample_mentions.append(
                    {
                        "person_id": dec.person_id,
                        "display_name": dec.display_name,
                        "sentiment": dec.sentiment,
                        "confidence": dec.confidence,
                        "probs": {
                            "fav": dec.prob_favorable,
                            "neu": dec.prob_neutral,
                            "unfav": dec.prob_unfavorable,
                        },
                    }
                )

        if collect_samples:
            samples.append(
                {
                    "article_id": aid,
                    "source": source,
                    "title": title,
                    "url": art.get("url", ""),
                    "mentions": article_sample_mentions,
                }
            )

    upsert_res = api.upsert_news_sentiment(payload_items)
    result: dict[str, Any] = {
        "pending_articles": len(pending),
        "articles_classified": articles_classified,
        "mentions_classified": mentions_classified,
        "favorable": counts["favorable"],
        "neutral": counts["neutral"],
        "unfavorable": counts["unfavorable"],
        "input_tokens": input_tokens,
        "errors": errors,
        **upsert_res,
    }
    if collect_samples:
        result["samples"] = samples
    return result
