from app.repository.db import Database
from app.repository.people import PeopleIndex
from app.schemas import CabinetBatchRequest, CabinetBatchResponse
from app.text import sanitize_utf8mb3


class CabinetRepository:
    """Owns all SQL for govro_people and gov/ro people_history entries."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def upsert_batch(
        self, req: CabinetBatchRequest, people_index: PeopleIndex
    ) -> CabinetBatchResponse:
        inserted = 0
        updated = 0
        matched_people = 0

        if not req.members:
            return CabinetBatchResponse(inserted=0, updated=0, matched_people=0)

        observed_ts = int(req.observed_at.timestamp())

        with self._db.connection() as conn:
            with conn.cursor() as cur:
                for member in req.members:
                    name = sanitize_utf8mb3(member.name.strip())[:200]
                    title = sanitize_utf8mb3(member.title.strip())[:200]
                    link = sanitize_utf8mb3(member.url.strip())[:200]

                    status, match = people_index.resolve_one(name)
                    person_id = (
                        match.person_id
                        if status == "match" and match is not None
                        else 0
                    )
                    if person_id > 0:
                        matched_people += 1

                    # Match by (name, title) so returning ministers get a new term instead of stretching a 2012 term.
                    cur.execute(
                        """
                        SELECT id, idperson FROM govro_people
                        WHERE name = %s AND title = %s
                        ORDER BY mintime DESC
                        LIMIT 1
                        """,
                        (name, title),
                    )
                    row = cur.fetchone()
                    if row:
                        new_pid = int(row["idperson"] or 0) or person_id
                        cur.execute(
                            """
                            UPDATE govro_people
                            SET maxtime = GREATEST(maxtime, %s), link = %s, idperson = %s
                            WHERE id = %s
                            """,
                            (observed_ts, link, new_pid, int(row["id"])),
                        )
                        updated += 1
                    else:
                        cur.execute(
                            """
                            INSERT INTO govro_people
                              (name, idperson, title, mintime, maxtime, link)
                            VALUES
                              (%s, %s, %s, %s, %s, %s)
                            """,
                            (name, person_id, title, observed_ts, observed_ts, link),
                        )
                        inserted += 1

                    if person_id > 0:
                        cur.execute(
                            """
                            SELECT id FROM people_history
                            WHERE idperson = %s AND what = 'gov/ro'
                            LIMIT 1
                            """,
                            (person_id,),
                        )
                        if not cur.fetchone():
                            cur.execute(
                                """
                                INSERT INTO people_history
                                  (idperson, what, url, time)
                                VALUES
                                  (%s, 'gov/ro', 'www.gov.ro', %s)
                                """,
                                (person_id, observed_ts),
                            )

        return CabinetBatchResponse(
            inserted=inserted, updated=updated, matched_people=matched_people
        )
