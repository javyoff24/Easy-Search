"""Deterministic normalization helpers for Uzbek, Russian, and English queries.

No network calls, language models, or external services are used here.
"""
from __future__ import annotations

import re
import unicodedata

_APOSTROPHES = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u02bb": "'", "\u02bc": "'",
    "\u0060": "'", "\u00b4": "'", "\uff07": "'",
})
_SPACE = re.compile(r"\s+")
_WORD = re.compile(r"[\w]+(?:'[\w]+)*", re.UNICODE)

_LATIN_TO_CYR = {
    "sh": "ш", "ch": "ч", "ng": "нг", "ya": "я", "yu": "ю",
    "yo": "ё", "o'": "ў", "g'": "ғ",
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
    """Transliterate common Uzbek Latin digraphs to Cyrillic."""
    text = normalize_text(value)
    out: list[str] = []
    i = 0
    digraphs = ("sh", "ch", "ng", "ya", "yu", "yo", "o'", "g'")
    while i < len(text):
        pair = text[i:i + 2]
        if pair in digraphs:
            out.append(_LATIN_TO_CYR[pair])
            i += 2
            continue
        # Uzbek word-initial "ye" is commonly written with Cyrillic Е.
        if pair == "ye" and (i == 0 or not text[i - 1].isalpha()):
            out.append("е")
            i += 2
            continue
        char = text[i]
        out.append(_LATIN_TO_CYR.get(char, char))
        i += 1
    return "".join(out)


def cyrillic_to_latin(value: str) -> str:
    """Transliterate Cyrillic text to a practical Uzbek Latin search form."""
    text = normalize_text(value)
    out: list[str] = []
    for index, char in enumerate(text):
        if char == "е" and (index == 0 or not text[index - 1].isalpha()):
            out.append("ye")
        else:
            out.append(_CYR_TO_LAT.get(char, char))
    return "".join(out)


def tokenize(value: str) -> list[str]:
    """Return normalized Unicode word tokens, retaining Uzbek apostrophes."""
    return _WORD.findall(normalize_text(value))


def query_variants(value: str) -> tuple[str, ...]:
    """Return distinct Latin/Cyrillic query forms, original first."""
    original = normalize_text(value)
    if not original:
        return ()
    variants = [original]
    for candidate in (latin_to_cyrillic(original), cyrillic_to_latin(original)):
        candidate = normalize_text(candidate)
        if candidate and candidate not in variants:
            variants.append(candidate)
    return tuple(variants)


# Small, explicit Uzbek synonym groups. These are lexical rules, not AI.
_SYNONYM_GROUPS = (
    ("avtomobil", "mashina", "avto"),
    ("yangilik", "xabar"),
    ("telefon", "smartfon"),
    ("shifokor", "doktor"),
    ("ta'lim", "o'qish"),
    ("internet", "tarmoq"),
    ("kompyuter", "pc"),
)
_SYNONYMS: dict[str, tuple[str, ...]] = {}
for _group in _SYNONYM_GROUPS:
    for _term in _group:
        _SYNONYMS[_term] = tuple(term for term in _group if term != _term)


def synonym_variants(value: str) -> tuple[str, ...]:
    """Return the original query plus safe one-term Uzbek synonym alternatives."""
    original = normalize_text(value)
    tokens = tokenize(original)
    variants = [original] if original else []
    for index, token in enumerate(tokens):
        for synonym in _SYNONYMS.get(token, ()):
            alternative = list(tokens)
            alternative[index] = synonym
            candidate = " ".join(alternative)
            if candidate not in variants:
                variants.append(candidate)
    return tuple(variants)
