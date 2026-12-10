from app.repository.db import Database
from app.schemas import NewsArticleIn, NewsBatchResponse
from app.text import sanitize_utf8mb3


class NewsRepository:
    """Owns all SQL for news_articles, news_people, and news_qualifiers."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def upsert_batch(self, articles: list[NewsArticleIn]) -> NewsBatchResponse:
        inserted = 0
        existing = 0
        people_linked = 0
        qualifiers_added = 0

        if not articles:
            return NewsBatchResponse(
                inserted=0, existing=0, people_linked=0, qualifiers_added=0
            )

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
        )
