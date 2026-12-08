"""Safe parser for classic search operators (no external services or ML)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

_TOKEN = re.compile(r'"([^"\n]{1,200})"|(\S+)')
_DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.I)


@dataclass(frozen=True, slots=True)
class SearchOperators:
    text: str
    phrases: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    site: str | None = None
    language: str | None = None
    before: str | None = None
    after: str | None = None


def _valid_date(value: str) -> str | None:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return None


def parse_search_operators(query: str) -> SearchOperators:
    """Parse supported operators; invalid operators remain ordinary search text."""
    terms: list[str] = []
    phrases: list[str] = []
    excluded: list[str] = []
    site = language = before = after = None
    for match in _TOKEN.finditer(query or ""):
        phrase, raw = match.groups()
        if phrase is not None:
            if phrase.strip():
                phrases.append(phrase.strip())
            continue
        token = raw.strip()
        lowered = token.casefold()
        if lowered.startswith("site:"):
            candidate = token[5:].strip().lower().rstrip(".")
            if _DOMAIN.fullmatch(candidate):
                site = candidate
                continue
        elif lowered.startswith("lang:"):
            candidate = token[5:].strip()
            if candidate in {"uz-Latn", "uz-Cyrl", "ru", "en"}:
                language = candidate
                continue
        elif lowered.startswith("before:"):
            candidate = _valid_date(token[7:])
            if candidate:
                before = candidate
                continue
        elif lowered.startswith("after:"):
            candidate = _valid_date(token[6:])
            if candidate:
                after = candidate
                continue
        if token.startswith("-") and len(token) > 1:
            excluded.append(token[1:])
        else:
            terms.append(token)
    return SearchOperators(
        text=" ".join(terms), phrases=tuple(phrases),
        excluded=tuple(excluded), site=site, language=language,
        before=before, after=after,
    )
