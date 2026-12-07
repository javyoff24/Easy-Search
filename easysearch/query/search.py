"""SQLite FTS5 retrieval with BM25 ranking and safe query construction."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from easysearch.db.database import get_connection, initialize_database
from easysearch.query.normalize import query_variants, tokenize

_FTS_SPECIAL = re.compile(r'["*:^{}()]')


@dataclass(frozen=True, slots=True)
class SearchResult:
    page_id: int
    url: str
    title: str
    description: str
    snippet: str
    language: str
    published_at: str | None
    score: float


@dataclass(frozen=True, slots=True)
class SearchResponse:
    query: str
    total: int
    results: tuple[SearchResult, ...]
    limit: int
    offset: int


def _quote_token(token: str) -> str:
    """Quote an FTS5 token so user input cannot inject FTS operators."""
    safe = _FTS_SPECIAL.sub(" ", token).strip()
    return '"' + safe.replace('"', '""') + '"' if safe else ""


def build_match_query(query: str) -> str:
    """Build OR-ed, AND-within-variant FTS expressions from user text."""
    branches: list[str] = []
    for variant in query_variants(query):
        tokens = tokenize(variant)
        quoted = [_quote_token(token) for token in tokens]
        quoted = [token for token in quoted if token]
        if quoted:
            branch = " AND ".join(quoted)
            if branch not in branches:
                branches.append(branch)
    return " OR ".join(f"({branch})" for branch in branches)


class SearchEngine:
    """Search indexed pages using SQLite FTS5's built-in BM25 ranker."""

    def __init__(self, database_path=None, max_limit: int = 50):
        self.database_path = database_path
        self.max_limit = max(1, int(max_limit))

    def search(self, query: str, limit: int = 10, offset: int = 0,
               language: str | None = None) -> SearchResponse:
        cleaned = (query or "").strip()
        safe_limit = min(self.max_limit, max(1, int(limit)))
        safe_offset = max(0, int(offset))
        if not cleaned:
            return SearchResponse(cleaned, 0, (), safe_limit, safe_offset)

        match_query = build_match_query(cleaned)
        if not match_query:
            return SearchResponse(cleaned, 0, (), safe_limit, safe_offset)

        initialize_database(self.database_path)
        connection = get_connection(self.database_path)
        try:
            filters = ["pages.duplicate_of_page_id IS NULL"]
            params: list[object] = [match_query]
            if language:
                filters.append("pages.language = ?")
                params.append(language)
            where = " AND ".join(filters)
            total = connection.execute(
                f"""SELECT COUNT(*) FROM pages_fts
                    JOIN pages ON pages.page_id = pages_fts.rowid
                    WHERE pages_fts MATCH ? AND {where}""",
                params,
            ).fetchone()[0]

            rows = connection.execute(
                f"""SELECT pages.page_id, pages.url, pages.title,
                           pages.description, pages.language, pages.published_at,
                           bm25(pages_fts, 8.0, 4.0, 1.0, 0.2) AS rank,
                           snippet(pages_fts, 2, '<mark>', '</mark>', ' … ', 28) AS excerpt
                    FROM pages_fts
                    JOIN pages ON pages.page_id = pages_fts.rowid
                    WHERE pages_fts MATCH ? AND {where}
                    ORDER BY rank ASC, pages.page_id DESC
                    LIMIT ? OFFSET ?""",
                [match_query, *params[1:], safe_limit, safe_offset],
            ).fetchall()

            results = tuple(
                SearchResult(
                    page_id=int(row["page_id"]),
                    url=row["url"],
                    title=row["title"] or row["url"],
                    description=row["description"] or "",
                    snippet=row["excerpt"] or "",
                    language=row["language"] or "unknown",
                    published_at=row["published_at"],
                    score=float(row["rank"]),
                )
                for row in rows
            )
            return SearchResponse(cleaned, int(total), results, safe_limit, safe_offset)
        except sqlite3.OperationalError as exc:
            # FTS5 reports syntax errors for some punctuation-only input.
            if "fts5" in str(exc).lower() or "syntax error" in str(exc).lower():
                return SearchResponse(cleaned, 0, (), safe_limit, safe_offset)
            raise
        finally:
            connection.close()


def search(query: str, limit: int = 10, offset: int = 0,
           language: str | None = None, database_path=None) -> SearchResponse:
    """Convenience function for one-off searches."""
    return SearchEngine(database_path=database_path).search(
        query, limit=limit, offset=offset, language=language
    )
