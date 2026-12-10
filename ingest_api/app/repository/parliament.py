from app.repository.db import Database
from app.repository.people import PeopleIndex
from app.schemas import ParliamentBatchRequest, ParliamentBatchResponse
from app.text import (
    canonical_name,
    is_reversed_display_name,
    normalize_display_name,
    normalize_name_parts,
    sanitize_utf8mb3,
    strip_diacritics,
)

# Map modern party abbreviations from 281.ro onto existing parties.name entries
# (notably USR -> PUSR because party id 26 'USR' is the 2008 minority 'Uniunea Sârbilor din România').
_PARTY_ALIASES: dict[str, tuple[str, str, int]] = {
    "usr": ("PUSR", "PARTIDUL UNIUNEA SALVAȚI ROMÂNIA (PUSR)", 0),
    "psd": ("PSD", "partidul social democrat", 0),
    "pnl": ("PNL", "partidul national liberal", 0),
    "udmr": ("UDMR", "uniunea democrata maghiara din romania", 0),
    "aur": ("AUR", "Alianța pentru Unirea Românilor", 0),
    "sos": ("S.O.S. România", "Partidul S.O.S. România", 0),
    "s.o.s. romania": ("S.O.S. România", "Partidul S.O.S. România", 0),
    "pot": ("POT", "Partidul Oamenilor Tineri", 0),
    "reper": ("REPER", "Reînnoim Proiectul European al României", 0),
    "forta dreptei": ("FD", "Forța Dreptei", 0),
    "minoritati": ("Minoritati", "minoritati", 1),
    "neafiliati": ("Independent", "candidat independent", 0),
    "independent": ("Independent", "candidat independent", 0),
    "independenti": ("Independent", "candidat independent", 0),
}


class ParliamentRepository:
    """Owns SQL for syncing parliamentary rosters (from 281.ro) into people, parties, and people_facts."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def _resolve_or_create_party(
        self, cur, raw_party: str
    ) -> tuple[int, bool]:
        clean = sanitize_utf8mb3(raw_party.strip())
        if not clean:
            return 0, False
        key = strip_diacritics(clean).lower()
        if key in _PARTY_ALIASES:
            short_name, long_name, is_min = _PARTY_ALIASES[key]
        else:
            short_name = clean[:50]
            long_name = clean[:150]
            is_min = 1 if "minorit" in key else 0

        cur.execute(
            "SELECT id FROM parties WHERE name = %s AND minoritati = %s ORDER BY id ASC LIMIT 1",
            (short_name, is_min),
        )
        row = cur.fetchone()
        if row:
            return int(row["id"]), False

        cur.execute(
            "INSERT INTO parties (name, long_name, minoritati) VALUES (%s, %s, %s)",
            (short_name[:50], long_name[:150], is_min),
        )
        return int(cur.lastrowid), True

    def _upsert_fact(
        self, cur, person_id: int, attribute: str, value: str, time_ms: int
    ) -> int:
        val = sanitize_utf8mb3(value.strip())
        if not val:
            return 0
        attr = attribute[:30]
        cur.execute(
            """
            SELECT id, value FROM people_facts
            WHERE idperson = %s AND attribute = %s
            ORDER BY time_ms DESC, id DESC
            LIMIT 1
            """,
            (person_id, attr),
        )
        row = cur.fetchone()
        if row and (row["value"] or "").strip() == val:
            return 0
        if row and attr.startswith("281/"):
            cur.execute(
                "UPDATE people_facts SET value = %s, time_ms = %s WHERE id = %s",
                (val, time_ms, int(row["id"])),
            )
            return 1
        cur.execute(
            """
            INSERT INTO people_facts (idperson, attribute, value, time_ms)
            VALUES (%s, %s, %s, %s)
            """,
            (person_id, attr, val, time_ms),
        )
        return 1

    def upsert_batch(
        self, req: ParliamentBatchRequest, people_index: PeopleIndex
    ) -> ParliamentBatchResponse:
        processed = 0
        people_created = 0
        people_matched = 0
        people_ambiguous = 0
        facts_upserted = 0
        parties_created = 0

        if not req.members:
            return ParliamentBatchResponse(
                processed=0,
                people_created=0,
                people_matched=0,
                people_ambiguous=0,
                facts_upserted=0,
                parties_created=0,
            )

        time_ms = int(req.observed_at.timestamp() * 1000)

        with self._db.connection() as conn:
            with conn.cursor() as cur:
                for member in req.members:
                    processed += 1
                    display_name = normalize_display_name(
                        sanitize_utf8mb3(member.full_name.strip())
                    )[:100]
                    parts = normalize_name_parts(display_name)
                    if len(parts) < 2:
                        continue

                    status, match = people_index.resolve_one(display_name)
                    if status == "ambiguous":
                        people_ambiguous += 1
                        continue

                    if status == "match" and match is not None:
                        person_id = match.person_id
                        people_matched += 1
                        fixed_existing = normalize_display_name(match.display_name)[:100]
                        if is_reversed_display_name(fixed_existing, display_name):
                            cur.execute(
                                "UPDATE people SET display_name = %s WHERE id = %s",
                                (display_name, person_id),
                            )
                            people_index.update_display_name(person_id, display_name)
                        elif fixed_existing and fixed_existing != match.display_name:
                            cur.execute(
                                "UPDATE people SET display_name = %s WHERE id = %s",
                                (fixed_existing, person_id),
                            )
                            people_index.update_display_name(person_id, fixed_existing)
                    else:
                        canon = canonical_name(display_name)[:100]
                        cur.execute(
                            "SELECT id FROM people WHERE name = %s LIMIT 1",
                            (canon,),
                        )
                        existing_row = cur.fetchone()
                        if existing_row:
                            person_id = int(existing_row["id"])
                            people_matched += 1
                        else:
                            cur.execute(
                                "INSERT INTO people (name, display_name, ext) VALUES (%s, %s, '')",
                                (canon, display_name),
                            )
                            person_id = int(cur.lastrowid)
                            people_created += 1
                            people_index.add_person(person_id, canon, display_name)

                    if member.party:
                        party_id, created_party = self._resolve_or_create_party(
                            cur, member.party
                        )
                        if created_party:
                            parties_created += 1
                        if party_id > 0:
                            facts_upserted += self._upsert_fact(
                                cur, person_id, "party", str(party_id), time_ms
                            )

                    facts: list[tuple[str, str]] = [
                        ("281/legislature", str(member.legislature)),
                        ("281/chamber", member.chamber),
                        ("281/county", member.county),
                        ("281/source_url", member.source_url),
                        ("281/profile_url", member.profile_url),
                        ("281/birth_date", member.birth_date),
                        ("281/wealth_url", member.wealth_url),
                        ("281/committees", "; ".join(member.committees[:10])),
                    ]
                    for attr, val in facts:
                        if val:
                            facts_upserted += self._upsert_fact(
                                cur, person_id, attr, val, time_ms
                            )

        return ParliamentBatchResponse(
            processed=processed,
            people_created=people_created,
            people_matched=people_matched,
            people_ambiguous=people_ambiguous,
            facts_upserted=facts_upserted,
            parties_created=parties_created,
        )
