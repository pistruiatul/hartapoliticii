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


# Start of the 2024-2028 Romanian Parliament legislature (2024-12-21T00:00:00Z, in ms).
_LEGISLATURE_2024_START_MS = 1734739200000


class ParliamentRepository:
    """Owns SQL for syncing parliamentary rosters (from 281.ro) into people, parties, people_facts, and people_history."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def _ensure_history_2024(
        self, cur, person_id: int, chamber: str, url: str
    ) -> int:
        what = "cdep/2024" if chamber == "deputies" else "senat/2024"
        clean_url = sanitize_utf8mb3(url.strip())[:250]
        cur.execute(
            "SELECT id, url FROM people_history WHERE idperson = %s AND what = %s LIMIT 1",
            (person_id, what),
        )
        row = cur.fetchone()
        if row:
            if clean_url and (row["url"] or "").strip() != clean_url:
                cur.execute(
                    "UPDATE people_history SET url = %s WHERE id = %s",
                    (clean_url, int(row["id"])),
                )
                return 1
            return 0
        cur.execute(
            """
            INSERT IGNORE INTO people_history (idperson, what, url, time)
            VALUES (%s, %s, %s, %s)
            """,
            (person_id, what, clean_url, _LEGISLATURE_2024_START_MS),
        )
        return 1 if cur.rowcount > 0 else 0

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

    def _existing_legislature(self, cur, person_id: int) -> int:
        cur.execute(
            """
            SELECT value FROM people_facts
            WHERE idperson = %s AND attribute = '281/legislature'
            ORDER BY time_ms DESC, id DESC
            LIMIT 1
            """,
            (person_id,),
        )
        row = cur.fetchone()
        if not row or not row["value"]:
            return 0
        try:
            return int(str(row["value"]).strip())
        except ValueError:
            return 0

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
        history_upserted = 0

        if not req.members:
            return ParliamentBatchResponse(
                processed=0,
                people_created=0,
                people_matched=0,
                people_ambiguous=0,
                facts_upserted=0,
                parties_created=0,
                history_upserted=0,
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

                    # Never overwrite newer-legislature facts with an older-legislature record
                    # (e.g. a 2020 entry resolving to the same person_id as a 2024 MP across chunks).
                    existing_leg = self._existing_legislature(cur, person_id)
                    if existing_leg > member.legislature:
                        continue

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
                    if member.attendance_unit:
                        facts.append(("281/att_unit", member.attendance_unit))
                    if member.attendance_present is not None:
                        facts.append(("281/att_present", str(member.attendance_present)))
                    if member.attendance_total is not None:
                        facts.append(("281/att_total", str(member.attendance_total)))
                    if member.attendance_pct is not None:
                        facts.append(("281/att_pct", f"{member.attendance_pct:.2f}"))
                    if member.votes_recorded is not None:
                        facts.append(("281/votes_recorded", str(member.votes_recorded)))
                    if member.votes_for is not None:
                        facts.append(("281/votes_for", str(member.votes_for)))
                    if member.votes_against is not None:
                        facts.append(("281/votes_against", str(member.votes_against)))
                    if member.votes_abstain is not None:
                        facts.append(("281/votes_abstain", str(member.votes_abstain)))
                    if member.votes_not_voted is not None:
                        facts.append(("281/votes_not_voted", str(member.votes_not_voted)))
                    if member.loyalty_pct is not None:
                        facts.append(("281/loyalty_pct", f"{member.loyalty_pct:.2f}"))
                    if member.maverick_pct is not None:
                        facts.append(("281/maverick_pct", f"{member.maverick_pct:.2f}"))
                    if member.maverick_votes is not None:
                        facts.append(("281/maverick_votes", str(member.maverick_votes)))
                    if member.maverick_total is not None:
                        facts.append(("281/maverick_total", str(member.maverick_total)))

                    for attr, val in facts:
                        if val:
                            facts_upserted += self._upsert_fact(
                                cur, person_id, attr, val, time_ms
                            )

                    if member.legislature == 2024:
                        history_upserted += self._ensure_history_2024(
                            cur,
                            person_id,
                            member.chamber,
                            member.source_url or member.profile_url,
                        )

        return ParliamentBatchResponse(
            processed=processed,
            people_created=people_created,
            people_matched=people_matched,
            people_ambiguous=people_ambiguous,
            facts_upserted=facts_upserted,
            parties_created=parties_created,
            history_upserted=history_upserted,
        )
