import re

from app.repository.db import Database
from app.schemas import (
    DeclarationsBatchRequest,
    DeclarationsBatchResponse,
    DeclarationsCursorResponse,
)
from app.text import sanitize_utf8mb3

_IDS_RE = re.compile(r"[?&]ids=(\d+)")


class DeclarationsRepository:
    """Owns all SQL for people_declarations."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def get_cursor(
        self, source_prefix: str, check_urls: list[str] | None = None
    ) -> DeclarationsCursorResponse:
        prefix = source_prefix.strip()
        max_session_id = 0
        existing_urls: list[str] = []

        with self._db.connection() as conn:
            with conn.cursor() as cur:
                # Extract distinct session URLs (strip #person:seq fragment) matching prefix.
                cur.execute(
                    """
                    SELECT DISTINCT SUBSTRING_INDEX(source, '#', 1) AS base_url
                    FROM people_declarations
                    WHERE source LIKE %s
                    """,
                    (f"{prefix}%",),
                )
                for row in cur.fetchall():
                    m = _IDS_RE.search(row["base_url"] or "")
                    if m:
                        sid = int(m.group(1))
                        if sid > max_session_id:
                            max_session_id = sid

                for url in check_urls or []:
                    clean_url = url.strip()
                    if not clean_url:
                        continue
                    cur.execute(
                        "SELECT 1 AS found FROM people_declarations WHERE source LIKE %s LIMIT 1",
                        (f"{clean_url}%",),
                    )
                    if cur.fetchone():
                        existing_urls.append(clean_url)

        return DeclarationsCursorResponse(
            source_prefix=prefix,
            max_session_id=max_session_id,
            existing_urls=existing_urls,
        )

    def upsert_batch(
        self, req: DeclarationsBatchRequest
    ) -> DeclarationsBatchResponse:
        inserted = 0
        skipped = 0

        if not req.declarations:
            return DeclarationsBatchResponse(inserted=0, skipped=0)

        base_url = sanitize_utf8mb3(req.session_url.strip())
        ts = int(req.spoken_at.timestamp())

        with self._db.connection() as conn:
            with conn.cursor() as cur:
                for decl in req.declarations:
                    source = f"{base_url}#{decl.person_id}:{decl.sequence}"[:250]
                    html = sanitize_utf8mb3(decl.html.strip())
                    if not html:
                        skipped += 1
                        continue
                    cur.execute(
                        """
                        INSERT IGNORE INTO people_declarations
                          (idperson, source, time, declaration)
                        VALUES
                          (%s, %s, %s, %s)
                        """,
                        (decl.person_id, source, ts, html),
                    )
                    if cur.rowcount > 0:
                        inserted += 1
                    else:
                        skipped += 1

        return DeclarationsBatchResponse(inserted=inserted, skipped=skipped)
