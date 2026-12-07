"""Deterministic normalization helpers for Uzbek, Russian, and English queries.

No network calls, language models, or external services are used here.
"""
from __future__ import annotations

import re
import unicodedata

# Normalize the many apostrophe characters commonly used for Uzbek O' and G'.
_APOSTROPHES = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u02bb": "'", "\u02bc": "'",
    "\u0060": "'", "\u00b4": "'", "\uff07": "'",
})
_SPACE = re.compile(r"\s+")
_WORD = re.compile(r"[\w]+(?:'[\w]+)*", re.UNICODE)

# Longest digraphs must be processed before single letters.
_LATIN_TO_CYR = {
    "sh": "ш", "ch": "ч", "ng": "нг", "ya": "я", "yu": "ю",
    "o'": "ў", "g'": "ғ",
    "a": "а", "b": "б", "d": "д", "e": "е", "f": "ф",
    "g": "г", "h": "ҳ", "i": "и", "j": "ж", "k": "к",
    "l": "л", "m": "м", "n": "н", "o": "о", "p": "п",
    "q": "қ", "r": "р", "s": "с", "t": "т", "u": "у",
    "v": "в", "x": "х", "y": "й", "z": "з", "w": "в",
}
_CYR_TO_LAT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "ғ": "g'",
    "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z",
    "и": "i", "й": "y", "к": "k", "қ": "q", "л": "l",
    "м": "m", "н": "n", "о": "o", "ў": "o'", "п": "p",
    "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f",
    "х": "x", "ҳ": "h", "ц": "ts", "ч": "ch", "ш": "sh",
    "щ": "shch", "ъ": "'", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def normalize_text(value: str) -> str:
    """Case-fold, standardize apostrophes, Unicode, and whitespace."""
    value = unicodedata.normalize("NFKC", value or "").translate(_APOSTROPHES)
    return _SPACE.sub(" ", value.casefold()).strip()


def latin_to_cyrillic(value: str) -> str:
    """Transliterate Uzbek Latin text to Uzbek Cyrillic deterministically."""
    text = normalize_text(value)
    out: list[str] = []
    i = 0
    while i < len(text):
        pair = text[i:i + 2]
        if pair in ("sh", "ch", "ng", "ya", "yu", "o\u0027", "g\u0027"):
            out.append(_LATIN_TO_CYR[pair])
            i += 2
            continue
        char = text[i]
        out.append(_LATIN_TO_CYR.get(char, char))
        i += 1
    return "".join(out)


def cyrillic_to_latin(value: str) -> str:
    """Transliterate Cyrillic text to a practical Uzbek Latin search form."""
    text = normalize_text(value)
    return "".join(_CYR_TO_LAT.get(char, char) for char in text)


def tokenize(value: str) -> list[str]:
    """Return normalized Unicode word tokens, retaining Uzbek apostrophes."""
    return _WORD.findall(normalize_text(value))


def query_variants(value: str) -> tuple[str, ...]:
    """Return distinct Latin/Cyrillic query forms, original first."""
    original = normalize_text(value)
    if not original:
        return ()
    variants = [original]
    latin = latin_to_cyrillic(original)
    cyrillic = cyrillic_to_latin(original)
    for candidate in (latin, cyrillic):
        candidate = normalize_text(candidate)
        if candidate and candidate not in variants:
            variants.append(candidate)
    return tuple(variants)
