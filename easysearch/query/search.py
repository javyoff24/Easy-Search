""""SQLite FTS5 retrieval with BM25 and classical blended ranking."""
from __future__ import annotations

import re
import sqlite3
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass

from easysearch.config import config
from easysearch.db.database import get_connection, initialize_database
from easysearch.query.normalize import query_variants, synonym_variants, tokenize
from easysearch.query.operators import parse_search_operators
from easysearch.query.spell import autocomplete as vocabulary_autocomplete, correct_query
from easysearch.query.text import normalize_tokens
from easysearch.ranking.scorer import Candidate, diversify_by_domain, score_candidates

_FTS_SPECIAL = re.compile(r'["*:^{}()]')
_CANDIDATE_POOL_MAX = 5000


@dataclass(frozen=True, slots=True)
class SearchResult:
    page_id: int
    url: str
    title: str
    description: str
    snippet: str
    language: str
    published_at: str | None
    content_type: str
    score: float


@dataclass(frozen=True, slots=True)
class SearchResponse:
    query: str
    total: int
    results: tuple[SearchResult, ...]
    limit: int
    offset: int
    suggestion: str | None = None


def _quote_token(token: str) -> str:
    safe = _FTS_SPECIAL.sub(" ", token).strip()
    return '"' + safe.replace('"', '""') + '"' if safe else ""


def build_match_query(query: str) -> str:
    branches: list[str] = []
    expanded: list[str] = []
    for synonym_query in synonym_variants(query):
        for variant in query_variants(synonym_query):
            if variant not in expanded:
                expanded.append(variant)
    for variant in expanded:
        token_sets = [tokenize(variant)]
        for language in ("uz-Latn", "ru", "en"):
            stemmed = normalize_tokens(variant, language, drop_stopwords=False, stem=True)
            if stemmed and stemmed not in token_sets:
                token_sets.append(stemmed)
        for tokens in token_sets:
            quoted = [_quote_token(token) for token in tokens]
            quoted = [token for token in quoted if token]
            if quoted:
                branch = " AND ".join(quoted)
                if branch not in branches:
                    branches.append(branch)
    return " OR ".join(f"({branch})" for branch in branches)


class SearchEngine:
    """Search indexed pages with calibrated BM25, PageRank, and diversity."""
    def __init__(self, database_path=None, max_limit: int = 50,
                 candidate_pool_max: int = _CANDIDATE_POOL_MAX):
        self.database_path = database_path
        self.max_limit = max(1, int(max_limit))
        self.candidate_pool_max = max(100, int(candidate_pool_max))
        self._cache_ttl = 15.0
        self._cache_max_entries = 256
        self._cache: OrderedDict[tuple, tuple[float, SearchResponse]] = OrderedDict()
        self._cache_lock = threading.RLock()
        self._init_lock = threading.Lock()
        self._initialized = False

    def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        with self._init_lock:
            if not self._initialized:
                initialize_database(self.database_path)
                self._initialized = True

    def _cache_get(self, key: tuple):
        now = time.monotonic()
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires_at, response = entry
            if expires_at <= now:
                self._cache.pop(key, None)
                return None
            self._cache.move_to_end(key)
            return response

    def _cache_set(self, key: tuple, response: SearchResponse) -> None:
        with self._cache_lock:
            self._cache[key] = (time.monotonic() + self._cache_ttl, response)
            self._cache.move_to_end(key)
            while len(self._cache) > self._cache_max_entries:
                self._cache.popitem(last=False)

    def _search_exact(self, query: str, limit: int = 10, offset: int = 0,
                      language: str | None = None) -> SearchResponse:
        cleaned = (query or "").strip()
        safe_limit = min(self.max_limit, max(1, int(limit)))
        safe_offset = max(0, int(offset))
        if not cleaned:
            return SearchResponse(cleaned, 0, (), safe_limit, safe_offset)

        operators = parse_search_operators(cleaned)
        match_query = build_match_query(operators.text)
        for phrase in operators.phrases:
            phrase_clause = '"' + phrase.replace('"', '""') + '"'
            match_query = f"({match_query}) AND {phrase_clause}" if match_query else phrase_clause
        for excluded in operators.excluded:
            excluded_clause = _quote_token(excluded)
            if excluded_clause and match_query:
                match_query = f"({match_query}) NOT {excluded_clause}"
        if not match_query:
            return SearchResponse(cleaned, 0, (), safe_limit, safe_offset)

        self._ensure_initialized()
        connection = get_connection(self.database_path)
        try:
            filters = ["pages.duplicate_of_page_id IS NULL"]
            params: list[object] = [match_query]
            selected_language = language or operators.language
            if selected_language:
                filters.append("pages.language = ?")
                params.append(selected_language)
            if operators.site:
                filters.append("(lower(pages.domain) = ? OR lower(pages.domain) LIKE ?)")
                params.extend([operators.site, "%." + operators.site])
            if operators.before:
                filters.append("pages.published_at IS NOT NULL AND pages.published_at < ?")
                params.append(operators.before)
            if operators.after:
                filters.append("pages.published_at IS NOT NULL AND pages.published_at > ?")
                params.append(operators.after)
            where = " AND ".join(filters)
            total = int(connection.execute(
                f"""SELECT COUNT(*) FROM pages_fts
                    JOIN pages ON pages.page_id = pages_fts.rowid
                    WHERE pages_fts MATCH ? AND {where}""", params
            ).fetchone()[0])
            rows = connection.execute(
                f"""SELECT pages.page_id, pages.url, pages.title,
                           pages.description, pages.language, pages.published_at, pages.content_type,
                           pages.pagerank,
                           bm25(pages_fts, 8.0, 4.0, 1.0, 0.2) AS rank,
                           snippet(pages_fts, 2, '<mark>', '</mark>', ' … ', 28) AS excerpt
                    FROM pages_fts
                    JOIN pages ON pages.page_id = pages_fts.rowid
                    WHERE pages_fts MATCH ? AND {where}
                    ORDER BY rank ASC, pages.page_id DESC
                    LIMIT ?""",
                [match_query, *params[1:], self.candidate_pool_max],
            ).fetchall()
            candidates = [Candidate(
                page_id=int(row["page_id"]), url=row["url"],
                title=row["title"] or row["url"], description=row["description"] or "",
                snippet=row["excerpt"] or "", language=row["language"] or "unknown",
                published_at=row["published_at"], bm25_rank=float(row["rank"]),
                pagerank=float(row["pagerank"] or 0.0),
                content_type=row["content_type"] or "text/html",
            ) for row in rows]
            weights = config.ranking
            scored = score_candidates(
                cleaned, candidates,
                bm25_weight=weights.bm25_weight,
                pagerank_weight=weights.pagerank_weight,
                title_weight=weights.title_match_weight,
                description_weight=weights.description_match_weight,
                url_weight=weights.url_match_weight,
                exact_phrase_weight=weights.exact_phrase_weight,
            )
            diversified = diversify_by_domain(scored, max_per_domain=weights.max_results_per_domain)
            page = diversified[safe_offset:safe_offset + safe_limit]
            results = tuple(SearchResult(
                page_id=item.candidate.page_id, url=item.candidate.url,
                title=item.candidate.title, description=item.candidate.description,
                snippet=item.candidate.snippet, language=item.candidate.language,
                published_at=item.candidate.published_at,
                content_type=item.candidate.content_type if hasattr(item.candidate, "content_type") else "text/html",
                score=item.score,
            ) for item in page)
            return SearchResponse(cleaned, total, results, safe_limit, safe_offset)
        except sqlite3.OperationalError as exc:
            message = str(exc).lower()
            if "fts5" in message or "syntax error" in message or "no such column" in message:
                return SearchResponse(cleaned, 0, (), safe_limit, safe_offset)
            raise
        finally:
            connection.close()

    def suggest(self, prefix: str, limit: int = 8) -> list[str]:
        if not (prefix or "").strip():
            return []
        initialize_database(self.database_path)
        connection = get_connection(self.database_path)
        try:
            return vocabulary_autocomplete(connection, prefix, limit)
        finally:
            connection.close()

    def search(self, query: str, limit: int = 10, offset: int = 0,
               language: str | None = None) -> SearchResponse:
        cleaned = (query or "").strip()
        safe_limit = min(self.max_limit, max(1, int(limit)))
        safe_offset = max(0, int(offset))
        cache_key = (cleaned, safe_limit, safe_offset, language)
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        response = self._search_exact(cleaned, safe_limit, safe_offset, language)
        operators = parse_search_operators(cleaned)
        if response.total or not operators.text or safe_offset or operators.phrases or operators.excluded or operators.site or operators.before or operators.after:
            self._cache_set(cache_key, response)
            return response

        self._ensure_initialized()
        connection = get_connection(self.database_path)
        try:
            corrected = correct_query(connection, operators.text)
        finally:
            connection.close()
        if not corrected or corrected.casefold() == operators.text.casefold():
            self._cache_set(cache_key, response)
            return response
        retry_query = corrected
        retry = self._search_exact(retry_query, safe_limit, safe_offset, language)
        if not retry.total:
            self._cache_set(cache_key, response)
            return response
        corrected_response = SearchResponse(cleaned, retry.total, retry.results,
                                             retry.limit, retry.offset, suggestion=corrected)
        self._cache_set(cache_key, corrected_response)
        return corrected_response


def search(query: str, limit: int = 10, offset: int = 0,
           language: str | None = None, database_path=None) -> SearchResponse:
    return SearchEngine(database_path=database_path).search(
        query, limit=limit, offset=offset, language=language
    )
