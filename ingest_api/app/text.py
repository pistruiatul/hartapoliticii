import re
import unicodedata

# Explicit map for Romanian (both cedilla and comma-below) plus Hungarian/Central European letters.
_DIACRITICS_MAP = str.maketrans(
    {
        "ă": "a",
        "Ă": "A",
        "â": "a",
        "Â": "A",
        "î": "i",
        "Î": "I",
        "ș": "s",
        "Ș": "S",
        "ş": "s",
        "Ş": "S",
        "ț": "t",
        "Ț": "T",
        "ţ": "t",
        "Ţ": "T",
        "á": "a",
        "Á": "A",
        "é": "e",
        "É": "E",
        "í": "i",
        "Í": "I",
        "ó": "o",
        "Ó": "O",
        "ö": "o",
        "Ö": "O",
        "ő": "o",
        "Ő": "O",
        "ú": "u",
        "Ú": "U",
        "ü": "u",
        "Ü": "U",
        "ű": "u",
        "Ű": "U",
    }
)

_PART_SPLIT_RE = re.compile(r"[\s\-]+")
_NON_BMP_RE = re.compile(r"[\U00010000-\U0010FFFF]")
_HYPHEN_LOWER_RE = re.compile(r"(?<=-)([^\W\d_])")


def normalize_display_name(name: str) -> str:
    """Collapse whitespace and capitalize letters immediately following hyphens in capitalized tokens."""
    cleaned = " ".join((name or "").split())
    if not cleaned:
        return ""
    tokens: list[str] = []
    for tok in cleaned.split(" "):
        if "-" in tok and tok[0].isupper():
            tok = _HYPHEN_LOWER_RE.sub(lambda m: m.group(1).upper(), tok)
        tokens.append(tok)
    return " ".join(tokens)


def is_reversed_display_name(existing: str, incoming: str) -> bool:
    """Return True when existing is the 'Surname GivenName(s)' reversal of incoming 'GivenName(s) Surname'."""
    ex_tokens = [strip_diacritics(t).lower() for t in existing.split() if t]
    in_tokens = [strip_diacritics(t).lower() for t in incoming.split() if t]
    if len(ex_tokens) < 2 or len(ex_tokens) != len(in_tokens) or ex_tokens == in_tokens:
        return False
    for split_idx in range(1, len(ex_tokens)):
        if ex_tokens[split_idx:] + ex_tokens[:split_idx] == in_tokens:
            return True
    return False


def strip_diacritics(text: str) -> str:
    """Remove Romanian and Latin diacritics, returning ASCII-safe text."""
    mapped = text.translate(_DIACRITICS_MAP)
    decomposed = unicodedata.normalize("NFKD", mapped)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def sanitize_utf8mb3(text: str) -> str:
    """Strip 4-byte Unicode characters (e.g., emojis) unsupported by legacy MariaDB utf8 (utf8mb3) columns."""
    if not text:
        return ""
    return _NON_BMP_RE.sub("", text)


def normalize_name_parts(name: str) -> list[str]:
    """Parity with PHP Person::addNameToAllNames: split on whitespace/hyphens, strip diacritics, lowercase, dedupe, sort."""
    cleaned = name.strip("\n\t\r\0 \u00a0\x0b")
    if not cleaned:
        return []
    seen: set[str] = set()
    parts: list[str] = []
    for raw_part in _PART_SPLIT_RE.split(cleaned):
        token = strip_diacritics(raw_part.strip("\n\t\r\0 \u00a0\x0b")).lower()
        if token and token not in seen:
            seen.add(token)
            parts.append(token)
    parts.sort()
    return parts


def canonical_name(name: str) -> str:
    return " ".join(normalize_name_parts(name))


def distance_between_strings(left: str, right: str) -> int:
    """Parity with PHP string_utils.php distanceBetweenStrings (returns 0, 1, or >=2)."""
    len1 = len(left)
    len2 = len(right)
    if abs(len1 - len2) > 1:
        return abs(len1 - len2)

    i = 0
    j = 0
    diff = 0
    while i < len1 and j < len2:
        if left[i] == right[j]:
            i += 1
            j += 1
        elif len1 > len2:
            i += 1
            diff += 1
        elif len2 > len1:
            j += 1
            diff += 1
        else:
            i += 1
            j += 1
            diff += 1
        if diff > 1:
            return diff
    return diff + (len1 - i) + (len2 - j)


def approx_subset_distance(subset: list[str], superset: list[str]) -> int:
    """Parity with PHP Person::getApproxSubsetDistance (early-exits once distance > 1)."""
    dist = 0
    for elem in subset:
        best = 100
        for candidate in superset:
            d = distance_between_strings(elem, candidate)
            if d < best:
                best = d
                if best == 0:
                    break
        dist += best
        if dist > 1:
            return dist
    return dist
