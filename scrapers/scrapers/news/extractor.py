import re

from scrapers.common.text import normalize_whitespace, strip_diacritics

# Truncate before "Citește și" ("Read also") blocks so unrelated link teasers don't pollute NER.
_READ_ALSO_RE = re.compile(r"cite[șşs]te\s+[șşs]i", re.IGNORECASE)

# Split into sentence-like chunks on strong punctuation while keeping hyphens inside compound names.
_SPLIT_PUNCT_RE = re.compile(r"[.,;:!?()\[\]\"„”«»\n\r\t/\\|]+")

# Romanian uppercase & lowercase letters (supporting both cedilla and comma-below forms).
_UPPER = "A-ZĂÂÎȘŞȚŢÁÉÍÓÖŐÚÜŰ"
_LOWER = "a-zăâîșşțţáéíóöőúüű"
_CAP_WORD_RE = re.compile(
    rf"^[{_UPPER}][{_LOWER}]+(?:-[{_UPPER}][{_LOWER}]+)?$"
)
_ALL_CAPS_RE = re.compile(rf"^[{_UPPER}0-9\-]{{2,}}$")

# Common Romanian capitalized words that frequently appear at sentence starts or in titles/institutions.
_STOP_WORDS_ASCII = {
    "deputatul",
    "deputatului",
    "senatorul",
    "senatorului",
    "presedintele",
    "presedintelui",
    "ministrul",
    "ministrului",
    "premierul",
    "premierului",
    "vicepremierul",
    "primarul",
    "camera",
    "senatul",
    "senatului",
    "deputatilor",
    "parlamentul",
    "parlamentului",
    "parlamentului",
    "guvernul",
    "guvernului",
    "ministerul",
    "ministerului",
    "partidul",
    "partidului",
    "uniunea",
    "alianta",
    "romania",
    "romaniei",
    "romani",
    "bucuresti",
    "europa",
    "europeana",
    "european",
    "curtea",
    "consiliul",
    "comisia",
    "comisiei",
    "agentia",
    "autoritatea",
    "directia",
    "biroul",
    "instanta",
    "parchetul",
    "politia",
    "jandarmeria",
    "armata",
    "potrivit",
    "conform",
    "totodata",
    "astfel",
    "insa",
    "daca",
    "pentru",
    "despre",
    "dupa",
    "inainte",
    "intre",
    "printre",
    "catre",
    "asupra",
    "impotriva",
    "hotnews",
    "mediafax",
    "gandul",
    "adevarul",
    "ziarul",
    "financiar",
    "libertatea",
    "digi",
    "protv",
    "stirileprotv",
    "agerpres",
    "reuters",
    "luni",
    "marti",
    "miercuri",
    "joi",
    "vineri",
    "sambata",
    "duminica",
    "ianuarie",
    "februarie",
    "martie",
    "aprilie",
    "mai",
    "iunie",
    "iulie",
    "august",
    "septembrie",
    "octombrie",
    "noiembrie",
    "decembrie",
    "foto",
    "video",
    "live",
    "breaking",
    "update",
    "exclusiv",
}

_QUALIFIER_STOP_STARTS = {
    "a",
    "al",
    "ale",
    "ca",
    "care",
    "cand",
    "ce",
    "cel",
    "cea",
    "cei",
    "cele",
    "cu",
    "dar",
    "daca",
    "de",
    "despre",
    "din",
    "dupa",
    "el",
    "ea",
    "ei",
    "ele",
    "fiind",
    "in",
    "insa",
    "intrucat",
    "la",
    "nu",
    "pe",
    "pentru",
    "potrivit",
    "prin",
    "s-a",
    "sa",
    "se",
    "si",
    "sub",
    "sunt",
    "va",
    "vor",
}

_QUALIFIER_STOP_WORDS = {
    "a declarat",
    "a spus",
    "a afirmat",
    "a precizat",
    "a anuntat",
    "a adaugat",
    "a sustinut",
    "a subliniat",
    "a explicat",
    "a mentionat",
    "a transmis",
    "a aratat",
    "a cerut",
    "a decis",
    "a fost",
    "au fost",
    "este de parere",
    "potrivit",
    "care a",
    "nu a",
    "se va",
    "va fi",
}


def clean_article_text(text: str) -> str:
    cleaned = normalize_whitespace(text)
    m = _READ_ALSO_RE.search(cleaned)
    if m:
        cleaned = cleaned[: m.start()]
    return cleaned


_clean_article_text = clean_article_text


def extract_candidate_names(text: str) -> list[str]:
    """Extract contiguous 2-to-3 word capitalized sequences likely to be Romanian person names."""
    cleaned = _clean_article_text(text)
    if not cleaned:
        return []

    candidates: list[str] = []
    seen: set[str] = set()

    for segment in _SPLIT_PUNCT_RE.split(cleaned):
        words = segment.strip().split()
        run: list[str] = []

        def flush_run(tokens: list[str]) -> None:
            if len(tokens) < 2:
                return
            # Emit full run up to 3 words, plus overlapping 2-word windows when run is 3-4 words.
            if len(tokens) <= 3:
                full = " ".join(tokens)
                if full not in seen:
                    seen.add(full)
                    candidates.append(full)
            if len(tokens) >= 3:
                for i in range(len(tokens) - 1):
                    pair = f"{tokens[i]} {tokens[i + 1]}"
                    if pair not in seen:
                        seen.add(pair)
                        candidates.append(pair)
            if len(tokens) >= 4:
                for i in range(len(tokens) - 2):
                    triple = f"{tokens[i]} {tokens[i + 1]} {tokens[i + 2]}"
                    if triple not in seen:
                        seen.add(triple)
                        candidates.append(triple)

        for word in words:
            word_clean = word.strip("'’`")
            if (
                len(word_clean) >= 2
                and not _ALL_CAPS_RE.match(word_clean)
                and _CAP_WORD_RE.match(word_clean)
                and strip_diacritics(word_clean).lower() not in _STOP_WORDS_ASCII
            ):
                run.append(word_clean)
            else:
                flush_run(run)
                run = []
        flush_run(run)

    return candidates


def extract_qualifiers(text: str, names: list[str]) -> list[tuple[str, str]]:
    """Extract appositive role phrases like 'Alexandru Nazare, ministrul finanțelor,'."""
    cleaned = _clean_article_text(text)
    if not cleaned or not names:
        return []

    results: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for name in names:
        pattern = re.compile(rf"{re.escape(name)}\s*,\s*([^.,;:!?\"„”\n]{{4,80}})[.,;]")
        for match in pattern.finditer(cleaned):
            phrase = normalize_whitespace(match.group(1))
            if not phrase or len(phrase) > 80:
                continue
            words = phrase.split()
            if len(words) < 2:
                continue
            phrase_ascii = strip_diacritics(phrase).lower()
            first_word = strip_diacritics(words[0]).lower()
            if first_word in _QUALIFIER_STOP_STARTS:
                continue
            if any(stop in phrase_ascii for stop in _QUALIFIER_STOP_WORDS):
                continue
            key = (name, phrase)
            if key not in seen:
                seen.add(key)
                results.append(key)

    return results
