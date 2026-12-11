import hashlib
import time

from app.repository.db import Database
from app.schemas import (
    NewsArticleIn,
    NewsBatchResponse,
    NewsSentimentBatchResponse,
    NewsSentimentItemIn,
    NewsSentimentPendingResponse,
    PendingSentimentArticle,
    PendingSentimentPerson,
)
from app.text import sanitize_utf8mb3

_CREATE_ARTICLE_TEXTS_SQL = """
CREATE TABLE IF NOT EXISTS news_article_texts (
  idarticle INT(11) NOT NULL,
  body_text MEDIUMTEXT NOT NULL,
  text_hash CHAR(64) NOT NULL,
  fetched_at INT(11) NOT NULL,
  PRIMARY KEY (idarticle)
) ENGINE=InnoDB DEFAULT CHARSET=utf8
"""

_CREATE_PEOPLE_SENTIMENT_SQL = """
CREATE TABLE IF NOT EXISTS news_people_sentiment (
  idarticle INT(11) NOT NULL,
  idperson INT(11) NOT NULL,
  sentiment VARCHAR(16) NOT NULL,
  confidence FLOAT NOT NULL,
  prob_favorable FLOAT NOT NULL DEFAULT 0,
  prob_neutral FLOAT NOT NULL DEFAULT 0,
  prob_unfavorable FLOAT NOT NULL DEFAULT 0,
  model VARCHAR(64) NOT NULL,
  rubric_version VARCHAR(32) NOT NULL,
  classified_at INT(11) NOT NULL,
  PRIMARY KEY (idarticle, idperson),
  KEY idx_sentiment_person (idperson, sentiment),
  KEY idx_sentiment_rubric (rubric_version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8
"""


class NewsRepository:
    """Owns all SQL for news_articles, news_people, news_qualifiers, news_article_texts, and news_people_sentiment."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def ensure_schema(self) -> None:
        """Idempotently create additive news text and sentiment tables."""
        with self._db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(_CREATE_ARTICLE_TEXTS_SQL)
                cur.execute(_CREATE_PEOPLE_SENTIMENT_SQL)

    def upsert_batch(self, articles: list[NewsArticleIn]) -> NewsBatchResponse:
        inserted = 0
        existing = 0
        people_linked = 0
        qualifiers_added = 0
        texts_saved = 0

        if not articles:
            return NewsBatchResponse(
                inserted=0,
                existing=0,
                people_linked=0,
                qualifiers_added=0,
                texts_saved=0,
            )

        now_ts = int(time.time())
        with self._db.connection() as conn:
            with conn.cursor() as cur:
                for art in articles:
                    link = sanitize_utf8mb3(art.url.strip())[:300]
                    title = sanitize_utf8mb3(art.title.strip())
                    photo = sanitize_utf8mb3(art.photo_url.strip())
                    place = sanitize_utf8mb3(art.place.strip())[:50]
                    source = sanitize_utf8mb3(art.source.strip())[:40]
                    ts = int(art.published_at.timestamp())

                    cur.execute(
                        "SELECT id FROM news_articles WHERE link = %s LIMIT 1",
                        (link,),
                    )
                    row = cur.fetchone()
                    if row:
                        article_id = int(row["id"])
                        existing += 1
                    else:
                        cur.execute(
                            """
                            INSERT INTO news_articles
                              (time, place, link, title, photo, source, score, votes)
                            VALUES
                              (%s, %s, %s, %s, %s, %s, 0, 0)
                            """,
                            (ts, place, link, title, photo, source),
                        )
                        article_id = int(cur.lastrowid)
                        inserted += 1

                    body_text = sanitize_utf8mb3(art.body_text.strip())[:50000]
                    if body_text:
                        text_hash = hashlib.sha256(
                            body_text.encode("utf-8")
                        ).hexdigest()
                        cur.execute(
                            """
                            INSERT INTO news_article_texts
                              (idarticle, body_text, text_hash, fetched_at)
                            VALUES
                              (%s, %s, %s, %s)
                            ON DUPLICATE KEY UPDATE
                              body_text = IF(CHAR_LENGTH(VALUES(body_text)) > CHAR_LENGTH(body_text), VALUES(body_text), body_text),
                              text_hash = IF(CHAR_LENGTH(VALUES(body_text)) > CHAR_LENGTH(body_text), VALUES(text_hash), text_hash),
                              fetched_at = IF(CHAR_LENGTH(VALUES(body_text)) > CHAR_LENGTH(body_text), VALUES(fetched_at), fetched_at)
                            """,
                            (article_id, body_text, text_hash, now_ts),
                        )
                        if cur.rowcount > 0:
                            texts_saved += 1

                    for pid in sorted({p for p in art.person_ids if p > 0}):
                        cur.execute(
                            "INSERT IGNORE INTO news_people (idperson, idarticle) VALUES (%s, %s)",
                            (pid, article_id),
                        )
                        people_linked += cur.rowcount

                    for q in art.qualifiers:
                        q_name = sanitize_utf8mb3(q.name.strip())[:100]
                        q_text = sanitize_utf8mb3(q.qualifier.strip())[:200]
                        if not q_name or not q_text:
                            continue
                        cur.execute(
                            """
                            SELECT id FROM news_qualifiers
                            WHERE name = %s AND idarticle = %s
                            LIMIT 1
                            """,
                            (q_name, article_id),
                        )
                        if not cur.fetchone():
                            cur.execute(
                                """
                                INSERT INTO news_qualifiers
                                  (idarticle, idperson, name, qualifier, approved)
                                VALUES
                                  (%s, %s, %s, %s, 0)
                                """,
                                (article_id, max(0, q.person_id), q_name, q_text),
                            )
                            qualifiers_added += 1

        return NewsBatchResponse(
            inserted=inserted,
            existing=existing,
            people_linked=people_linked,
            qualifiers_added=qualifiers_added,
            texts_saved=texts_saved,
        )

    def get_pending_sentiment(
        self,
        limit: int = 50,
        rubric_version: str = "v1",
        reclassify: bool = False,
        since_days: int = 30,
    ) -> NewsSentimentPendingResponse:
        min_time = int(time.time()) - (since_days * 86400) if since_days > 0 else 0
        rubric_clean = sanitize_utf8mb3(rubric_version.strip())[:32]

        if reclassify:
            pending_condition = "(s.idarticle IS NULL OR s.rubric_version != %s)"
            params_articles: list[object] = [rubric_clean]
        else:
            pending_condition = "s.idarticle IS NULL"
            params_articles = []

        time_clause = ""
        if min_time > 0:
            time_clause = "AND a.time >= %s"
            params_articles.append(min_time)

        params_articles.append(limit)

        with self._db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT DISTINCT a.id, a.source, a.link, a.title, a.time, t.body_text
                    FROM news_articles AS a
                    INNER JOIN news_article_texts AS t ON t.idarticle = a.id
                    INNER JOIN news_people AS np ON np.idarticle = a.id
                    LEFT JOIN news_people_sentiment AS s
                      ON s.idarticle = np.idarticle AND s.idperson = np.idperson
                    WHERE a.source != 'ugc'
                      AND CHAR_LENGTH(t.body_text) > 0
                      AND {pending_condition}
                      {time_clause}
                    ORDER BY a.time DESC, a.id DESC
                    LIMIT %s
                    """,
                    tuple(params_articles),
                )
                article_rows = cur.fetchall()
                if not article_rows:
                    return NewsSentimentPendingResponse(articles=[])

                article_ids = [int(r["id"]) for r in article_rows]
                placeholders = ", ".join(["%s"] * len(article_ids))

                people_params: list[object] = list(article_ids)
                if reclassify:
                    people_condition = "(s.idarticle IS NULL OR s.rubric_version != %s)"
                    people_params.append(rubric_clean)
                else:
                    people_condition = "s.idarticle IS NULL"

                cur.execute(
                    f"""
                    SELECT np.idarticle, np.idperson, COALESCE(p.display_name, p.name) AS display_name
                    FROM news_people AS np
                    INNER JOIN people AS p ON p.id = np.idperson
                    LEFT JOIN news_people_sentiment AS s
                      ON s.idarticle = np.idarticle AND s.idperson = np.idperson
                    WHERE np.idarticle IN ({placeholders})
                      AND {people_condition}
                    ORDER BY np.idarticle DESC, np.idperson ASC
                    """,
                    tuple(people_params),
                )
                people_by_article: dict[int, list[PendingSentimentPerson]] = {}
                for prow in cur.fetchall():
                    aid = int(prow["idarticle"])
                    people_by_article.setdefault(aid, []).append(
                        PendingSentimentPerson(
                            person_id=int(prow["idperson"]),
                            display_name=(prow["display_name"] or "").strip(),
                        )
                    )

        articles: list[PendingSentimentArticle] = []
        for row in article_rows:
            aid = int(row["id"])
            people = people_by_article.get(aid, [])
            if not people:
                continue
            articles.append(
                PendingSentimentArticle(
                    article_id=aid,
                    source=(row["source"] or "").strip(),
                    url=(row["link"] or "").strip(),
                    title=(row["title"] or "").strip(),
                    published_at=int(row["time"] or 0),
                    body_text=(row["body_text"] or "").strip(),
                    people=people,
                )
            )
        return NewsSentimentPendingResponse(articles=articles)

    def upsert_sentiment_batch(
        self, items: list[NewsSentimentItemIn]
    ) -> NewsSentimentBatchResponse:
        if not items:
            return NewsSentimentBatchResponse(upserted=0)

        now_ts = int(time.time())
        upserted = 0
        with self._db.connection() as conn:
            with conn.cursor() as cur:
                for item in items:
                    model = sanitize_utf8mb3(item.model.strip())[:64]
                    rubric = sanitize_utf8mb3(item.rubric_version.strip())[:32]
                    cur.execute(
                        """
                        INSERT INTO news_people_sentiment
                          (idarticle, idperson, sentiment, confidence,
                           prob_favorable, prob_neutral, prob_unfavorable,
                           model, rubric_version, classified_at)
                        VALUES
                          (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON DUPLICATE KEY UPDATE
                          sentiment = VALUES(sentiment),
                          confidence = VALUES(confidence),
                          prob_favorable = VALUES(prob_favorable),
                          prob_neutral = VALUES(prob_neutral),
                          prob_unfavorable = VALUES(prob_unfavorable),
                          model = VALUES(model),
                          rubric_version = VALUES(rubric_version),
                          classified_at = VALUES(classified_at)
                        """,
                        (
                            item.article_id,
                            item.person_id,
                            item.sentiment,
                            item.confidence,
                            item.prob_favorable,
                            item.prob_neutral,
                            item.prob_unfavorable,
                            model,
                            rubric,
                            now_ts,
                        ),
                    )
                    upserted += 1

        return NewsSentimentBatchResponse(upserted=upserted)
