import html
import re
import unicodedata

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
    }
)

_WS_RE = re.compile(r"\s+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def strip_diacritics(text: str) -> str:
    mapped = text.translate(_DIACRITICS_MAP)
    decomposed = unicodedata.normalize("NFKD", mapped)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_whitespace(text: str) -> str:
    return _WS_RE.sub(" ", html.unescape(text or "")).strip()


def html_to_plain_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = _HTML_TAG_RE.sub(" ", raw_html)
    return normalize_whitespace(text)
