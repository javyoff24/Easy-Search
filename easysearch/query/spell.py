"""Offline lexical spelling correction and autocomplete from indexed vocabulary."""
from __future__ import annotations
import sqlite3
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein
from easysearch.query.normalize import normalize_text, tokenize


def _term_candidates(connection: sqlite3.Connection, token: str, cap: int = 5000) -> list[str]:
    if not token or len(token) < 4:
        return []
    rows = connection.execute(
        """SELECT term FROM vocabulary_fts
           WHERE substr(term, 1, 1) = ? AND length(term) BETWEEN ? AND ?
           ORDER BY cnt DESC LIMIT ?""",
        (token[0], max(3, len(token) - 2), len(token) + 2, cap),
    ).fetchall()
    return [str(row[0]) for row in rows]


def correct_query(connection: sqlite3.Connection, query: str) -> str | None:
    """Suggest corrections only when edit distance and similarity are convincing."""
    tokens = tokenize(normalize_text(query))
    if not tokens:
        return None
    corrected = list(tokens)
    changed = False
    for index, token in enumerate(tokens):
        if len(token) < 4:
            continue
        best_term, best_score = token, 0.0
        for candidate in _term_candidates(connection, token):
            if candidate == token:
                best_term, best_score = token, 100.0
                break
            distance = Levenshtein.distance(token, candidate, score_cutoff=2)
            if distance > 2:
                continue
            score = fuzz.ratio(token, candidate)
            if score > best_score:
                best_term, best_score = candidate, score
        threshold = 84 if len(token) < 7 else 78
        if best_term != token and best_score >= threshold:
            corrected[index] = best_term
            changed = True
    return " ".join(corrected) if changed else None


def autocomplete(connection: sqlite3.Connection, prefix: str, limit: int = 8) -> list[str]:
    """Return frequent indexed terms that start with the final typed token."""
    tokens = tokenize(normalize_text(prefix))
    if not tokens or len(tokens[-1]) < 2:
        return []
    value = tokens[-1]
    safe_limit = min(20, max(1, int(limit)))
    rows = connection.execute(
        """SELECT term FROM vocabulary_fts
           WHERE substr(term, 1, ?) = ?
           ORDER BY cnt DESC, term ASC LIMIT ?""",
        (len(value), value, safe_limit),
    ).fetchall()
    return [str(row[0]) for row in rows]
