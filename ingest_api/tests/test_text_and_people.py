from app.repository.people import IndexedPerson, PeopleIndex
from app.text import (
    approx_subset_distance,
    canonical_name,
    distance_between_strings,
    is_reversed_display_name,
    normalize_display_name,
    normalize_name_parts,
    sanitize_utf8mb3,
    strip_diacritics,
)


def _make_index() -> PeopleIndex:
    rows = [
        (453, "antonescu crin george laurentiu", "Crin Antonescu"),
        (3200, "alexandru nazare", "Alexandru Nazare"),
        (379, "hunor kelemen", "Kelemen Hunor"),
        (59, "bela marko", "Markó Béla"),
        (506, "corlatean titus", "Titus Corlăţean"),
        (1001, "ion popescu", "Ion Popescu"),
        (1002, "ion popescu vasile", "Ion Vasile Popescu"),
    ]
    indexed = []
    for pid, name, display in rows:
        parts = normalize_name_parts(name)
        indexed.append(
            IndexedPerson(
                person_id=pid,
                canonical_name=" ".join(parts),
                display_name=display,
                parts=tuple(parts),
            )
        )
    return PeopleIndex(indexed)


def test_strip_diacritics_cedilla_and_comma_below():
    assert strip_diacritics("Ștefan Ţuţea Ăă Ââ Îî") == "Stefan Tutea Aa Aa Ii"
    assert strip_diacritics("Markó Béla László") == "Marko Bela Laszlo"


def test_sanitize_utf8mb3_strips_emojis():
    assert sanitize_utf8mb3("Știre 🔥 importantă 🚀!") == "Știre  importantă !"


def test_normalize_name_parts_parity():
    assert normalize_name_parts("Corlățean, Titus".replace(",", "")) == ["corlatean", "titus"]
    assert canonical_name("Mihai-Răzvan Ungureanu") == "mihai razvan ungureanu"


def test_normalize_display_name_and_reversal():
    assert normalize_display_name("Iulian-alexandru Muraru") == "Iulian-Alexandru Muraru"
    assert normalize_display_name("Marius-alin   Vlad") == "Marius-Alin Vlad"
    assert normalize_display_name("Vicol-ciorbă Laura-cătălina") == "Vicol-Ciorbă Laura-Cătălina"
    assert is_reversed_display_name("Simion George-Nicolae", "George-Nicolae Simion") is True
    assert is_reversed_display_name("Vicol-Ciorbă Laura-Cătălina", "Laura-Cătălina Vicol-Ciorbă") is True
    assert is_reversed_display_name("Macovei Ilie Simona-Elena", "Simona-Elena Macovei Ilie") is True
    assert is_reversed_display_name("George-Nicolae Simion", "George-Nicolae Simion") is False
    assert is_reversed_display_name("Nicușor Dan", "Ilie Bolojan") is False


def test_distance_between_strings():
    assert distance_between_strings("ion", "ioan") == 1
    assert distance_between_strings("nicolae", "niculae") == 1
    assert distance_between_strings("moraru", "rotaru") == 2


def test_approx_subset_distance():
    assert approx_subset_distance(["ion", "pop"], ["pop", "ion"]) == 0
    assert approx_subset_distance(["ion", "pop"], ["duvaz", "ioan", "pop"]) == 1


def test_people_index_resolve_exact_subset_ambiguous_unmatched():
    idx = _make_index()
    matches, ambiguous, unmatched = idx.resolve_batch(
        [
            "Alexandru Nazare",
            "Crin Antonescu",
            "Titus Corlățean",
            "Markó Béla",
            "Ion Popescu",
            "Ion Popescu",  # duplicate input should be deduplicated
            "Vasile",  # single token should stay unmatched
            "Cineva Necunoscut",
        ]
    )
    assert matches["Alexandru Nazare"].person_id == 3200
    assert matches["Crin Antonescu"].person_id == 453
    assert matches["Titus Corlățean"].person_id == 506
    assert matches["Markó Béla"].person_id == 59
    # Exact canonical match wins even when another person has an extra middle name.
    assert matches["Ion Popescu"].person_id == 1001
    assert ambiguous == []
    assert "Vasile" in unmatched
    assert "Cineva Necunoscut" in unmatched


def test_people_index_does_not_fuzzy_match_similar_surnames():
    rows = [(9655, "barzu eugen florin", "Eugen - Florin Barzu")]
    idx = PeopleIndex(
        [
            IndexedPerson(pid, " ".join(normalize_name_parts(n)), d, tuple(normalize_name_parts(n)))
            for pid, n, d in rows
        ]
    )
    status, match = idx.resolve_one("Florin Barbu")
    assert status == "unmatched"
    assert match is None


def test_people_index_ambiguous_when_two_supersets_match():
    rows = [
        (1, "andrei ion popescu", "Ion Andrei Popescu"),
        (2, "ion popescu vasile", "Ion Vasile Popescu"),
    ]
    idx = PeopleIndex(
        [
            IndexedPerson(pid, " ".join(normalize_name_parts(n)), d, tuple(normalize_name_parts(n)))
            for pid, n, d in rows
        ]
    )
    status, match = idx.resolve_one("Ion Popescu")
    assert status == "ambiguous"
    assert match is None


def test_people_index_update_display_name_in_place():
    idx = _make_index()
    idx.update_display_name(3200, "Alexandru-Ion Nazare")
    status, match = idx.resolve_one("Alexandru Nazare")
    assert status == "match"
    assert match is not None
    assert match.display_name == "Alexandru-Ion Nazare"
    assert len(idx) == 7
