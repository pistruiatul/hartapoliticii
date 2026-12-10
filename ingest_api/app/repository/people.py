from dataclasses import dataclass

from app.repository.db import Database
from app.schemas import PersonMatch
from app.text import normalize_name_parts


@dataclass(frozen=True)
class IndexedPerson:
    person_id: int
    canonical_name: str
    display_name: str
    parts: tuple[str, ...]


class PeopleIndex:
    """In-memory person name resolver with parity to legacy PHP people_lib.php."""

    def __init__(self, people: list[IndexedPerson]) -> None:
        self._people = people
        self._by_canonical: dict[str, list[IndexedPerson]] = {}
        for person in people:
            self._by_canonical.setdefault(person.canonical_name, []).append(person)

    def __len__(self) -> int:
        return len(self._people)

    def add_person(
        self, person_id: int, raw_name: str, display_name: str
    ) -> IndexedPerson | None:
        """Add a newly inserted person to the live in-memory index so later requests resolve them immediately."""
        parts = normalize_name_parts(raw_name)
        if not parts:
            return None
        entry = IndexedPerson(
            person_id=person_id,
            canonical_name=" ".join(parts),
            display_name=display_name.strip(),
            parts=tuple(parts),
        )
        self._people.append(entry)
        self._by_canonical.setdefault(entry.canonical_name, []).append(entry)
        return entry

    def update_display_name(self, person_id: int, display_name: str) -> None:
        """Update display_name in-place for an already-indexed person without duplicating entries."""
        clean = display_name.strip()
        for idx, person in enumerate(self._people):
            if person.person_id == person_id:
                updated = IndexedPerson(
                    person_id=person.person_id,
                    canonical_name=person.canonical_name,
                    display_name=clean,
                    parts=person.parts,
                )
                self._people[idx] = updated
                bucket = self._by_canonical.get(person.canonical_name)
                if bucket:
                    for b_idx, b_person in enumerate(bucket):
                        if b_person.person_id == person_id:
                            bucket[b_idx] = updated
                return

    def resolve_one(self, query: str) -> tuple[str, PersonMatch | None]:
        """Resolve a candidate name. Returns ('match', PersonMatch) | ('ambiguous', None) | ('unmatched', None)."""
        parts = normalize_name_parts(query)
        # Never resolve single-token names (too ambiguous in press mentions).
        if len(parts) < 2:
            return ("unmatched", None)

        canonical = " ".join(parts)

        # 1. Exact canonical match (parity with personQueryIsNavigational).
        exact = self._by_canonical.get(canonical)
        if exact:
            if len(exact) == 1:
                p = exact[0]
                return (
                    "match",
                    PersonMatch(
                        person_id=p.person_id,
                        display_name=p.display_name,
                        canonical_name=p.canonical_name,
                    ),
                )
            return ("ambiguous", None)

        # 2. Exact token subset/superset match (distance == 0): matches "Crin Antonescu"
        # against "antonescu crin george laurentiu" without fuzzy-matching different surnames
        # like "Florin Barbu" -> "Eugen Florin Barzu".
        query_set = set(parts)
        matches: list[IndexedPerson] = []
        for person in self._people:
            p_set = set(person.parts)
            if not p_set:
                continue
            if query_set.issubset(p_set) or p_set.issubset(query_set):
                matches.append(person)

        if len(matches) == 1:
            p = matches[0]
            return (
                "match",
                PersonMatch(
                    person_id=p.person_id,
                    display_name=p.display_name,
                    canonical_name=p.canonical_name,
                ),
            )
        if len(matches) > 1:
            return ("ambiguous", None)
        return ("unmatched", None)

    def resolve_batch(
        self, names: list[str]
    ) -> tuple[dict[str, PersonMatch], list[str], list[str]]:
        matches: dict[str, PersonMatch] = {}
        ambiguous: list[str] = []
        unmatched: list[str] = []
        seen: set[str] = set()

        for raw in names:
            name = raw.strip()
            if not name or name in seen:
                continue
            seen.add(name)
            status, match = self.resolve_one(name)
            if status == "match" and match is not None:
                matches[name] = match
            elif status == "ambiguous":
                ambiguous.append(name)
            else:
                unmatched.append(name)

        return matches, ambiguous, unmatched


class PeopleRepository:
    def __init__(self, db: Database) -> None:
        self._db = db

    def load_index(self) -> PeopleIndex:
        indexed: list[IndexedPerson] = []
        with self._db.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, name, display_name FROM people")
                for row in cur.fetchall():
                    parts = normalize_name_parts(row["name"] or "")
                    if not parts:
                        continue
                    indexed.append(
                        IndexedPerson(
                            person_id=int(row["id"]),
                            canonical_name=" ".join(parts),
                            display_name=(row["display_name"] or "").strip(),
                            parts=tuple(parts),
                        )
                    )
        return PeopleIndex(indexed)
