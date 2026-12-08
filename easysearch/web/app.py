"""FastAPI application for the EasySearch web interface."""
from __future__ import annotations

import asyncio
import html
import logging
import os
import re
import sqlite3
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from easysearch.config import config
from easysearch.crawler.engine import AsyncCrawler
from easysearch.db.database import get_connection, initialize_database
from easysearch.indexer.pipeline import PageIndexer
from easysearch.query.search import SearchEngine
from easysearch.ranking.pagerank import calculate_pagerank
from easysearch.web.security import SlidingWindowRateLimiter

logger = logging.getLogger(__name__)
WEB_DIR = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=str(WEB_DIR / "templates"))
_ALLOWED_LANGUAGES = {"uz-Latn", "uz-Cyrl", "ru", "en", "unknown"}
_MARK_TAG = re.compile(r"(<mark>|</mark>)")


def safe_highlighted_snippet(value: str) -> Markup:
    """Allow only FTS5's mark tags; escape every character from page content."""
    pieces = _MARK_TAG.split(value or "")
    rendered = []
    for piece in pieces:
        if piece == "<mark>":
            rendered.append("<mark>")
        elif piece == "</mark>":
            rendered.append("</mark>")
        else:
            rendered.append(html.escape(piece))
    return Markup("".join(rendered))


def create_app(database_path: str | Path | None = None) -> FastAPI:
    """Create an app; an optional database path makes isolated tests easy."""
    engine = SearchEngine(database_path=database_path)
    app = FastAPI(title="EasySearch", version="0.8.0")
    app.state.rate_limiter = SlidingWindowRateLimiter(max_clients=10_000)
    app.state.rate_limits = {
        "/api/search": (60, 60),
        "/api/suggest": (90, 60),
        "/api/status": (30, 60),
        "/search": (120, 60),
    }

    @app.middleware("http")
    async def apply_security_controls(request: Request, call_next):
        """Apply bounded per-client limits and baseline browser security headers."""
        policy = app.state.rate_limits.get(request.url.path)
        rate_headers = {}
        if policy:
            limit, window = policy
            # Do not trust arbitrary X-Forwarded-For values: clients can spoof them.
            client_key = request.client.host if request.client else "unknown"
            allowed, remaining, retry_after = app.state.rate_limiter.check(
                f"{client_key}:{request.url.path}", limit=limit, window_seconds=window
            )
            rate_headers = {
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": str(remaining),
            }
            if not allowed:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please try again later."},
                    headers={**rate_headers, "Retry-After": str(retry_after)},
                )
            else:
                response = await call_next(request)
                response.headers.update(rate_headers)
        else:
            response = await call_next(request)

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if request.url.scheme == "https":
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")

    @app.on_event("startup")
    async def start_demo_crawl() -> None:
        """Populate a small demo index when explicitly enabled by deployment config."""
        enabled = os.getenv("EASYSEARCH_BOOTSTRAP_CRAWL", "0").strip().lower()
        if enabled not in {"1", "true", "yes"}:
            return

        async def populate() -> None:
            try:
                initialize_database(database_path)
                seeds = config.crawler.seed_urls
                if not seeds:
                    logger.error("Demo crawl enabled but EASYSEARCH_SEEDS is empty")
                    return
                crawler = AsyncCrawler(database_path=database_path)
                added = await crawler.seed(seeds)
                logger.info("EasySearch demo crawl seeded %d URLs", added)

                # Index pages while the crawl is running so the search box
                # becomes useful before the entire crawl queue is exhausted.
                crawl_task = asyncio.create_task(crawler.crawl())

                async def index_during_crawl():
                    totals = {
                        "processed": 0, "indexed": 0, "duplicates": 0,
                        "empty": 0, "failed": 0,
                    }
                    indexer = PageIndexer(database_path)

                    async def run_batch(size: int) -> int:
                        stats = await asyncio.to_thread(
                            indexer.index_pending, size, False
                        )
                        for key in totals:
                            totals[key] += getattr(stats, key)
                        if stats.processed:
                            logger.info("EasySearch incremental index batch: %s", stats)
                        return stats.processed

                    while not crawl_task.done():
                        await run_batch(50)
                        await asyncio.sleep(2)

                    while await run_batch(250) == 250:
                        pass
                    return totals

                index_task = asyncio.create_task(index_during_crawl())
                try:
                    crawl_stats = await crawl_task
                finally:
                    index_totals = await index_task
                retry_stats = await asyncio.to_thread(
                    PageIndexer(database_path).index_pending, 250, True
                )
                rank_stats = await asyncio.to_thread(
                    calculate_pagerank, database_path
                )
                logger.info(
                    "EasySearch demo index ready: crawl=%s index=%s retry=%s pagerank=%s",
                    crawl_stats, index_totals, retry_stats, rank_stats,
                )
            except Exception:
                logger.exception("EasySearch demo crawl/index failed")

        app.state.bootstrap_task = asyncio.create_task(populate())
    templates = TEMPLATES

    @app.get("/", include_in_schema=False)
    def home() -> RedirectResponse:
        return RedirectResponse(url="/search", status_code=307)

    @app.get("/health")
    def health() -> dict[str, str]:
        try:
            connection = get_connection(database_path)
            try:
                connection.execute("SELECT 1")
            finally:
                connection.close()
            return {"status": "ok", "service": "easysearch"}
        except sqlite3.Error:
            return {"status": "degraded", "service": "easysearch"}

    @app.get("/api/status")
    def api_status() -> dict:
        initialize_database(database_path)
        connection = get_connection(database_path)
        try:
            pages = connection.execute("SELECT COUNT(*) FROM pages_fts").fetchone()[0]
            crawled = connection.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
            pending = connection.execute(
                """SELECT COUNT(*) FROM pages
                   WHERE (raw_html <> '' OR raw_content IS NOT NULL) AND (
                     indexed_at IS NULL OR (
                       duplicate_of_page_id IS NULL AND NOT EXISTS (
                         SELECT 1 FROM pages_fts WHERE pages_fts.rowid = pages.page_id
                       )
                     )
                   )"""
            ).fetchone()[0]
            failed_indexing = connection.execute(
                "SELECT COUNT(*) FROM pages WHERE index_error IS NOT NULL AND indexed_at IS NULL"
            ).fetchone()[0]
            missing_html = connection.execute(
                "SELECT COUNT(*) FROM pages WHERE raw_html = '' AND raw_content IS NULL"
            ).fetchone()[0]
            pdf_documents = connection.execute(
                "SELECT COUNT(*) FROM pages WHERE content_type = 'application/pdf' AND indexed_at IS NOT NULL"
            ).fetchone()[0]
            other_documents = connection.execute(
                """SELECT COUNT(*) FROM pages WHERE content_type IN (
                   'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                   'text/plain') AND indexed_at IS NOT NULL"""
            ).fetchone()[0]
            empty = connection.execute(
                "SELECT COUNT(*) FROM pages WHERE indexed_at IS NOT NULL "
                "AND clean_text = '' AND duplicate_of_page_id IS NULL"
            ).fetchone()[0]
            queue = {
                row["status"]: row["total"]
                for row in connection.execute(
                    "SELECT status, COUNT(*) AS total FROM crawl_queue GROUP BY status"
                ).fetchall()
            }
            return {
                "status": "ok",
                "indexed_pages": pages,
                "crawled_pages": crawled,
                "pending_index_pages": pending,
                "index_failed_pages": failed_indexing,
                "empty_pages": empty,
                "pages_without_html": missing_html,
                "indexed_pdf_documents": pdf_documents,
                "indexed_other_documents": other_documents,
                "queue": queue,
            }
        finally:
            connection.close()

    @app.get("/api/search")
    def api_search(
        q: Annotated[str, Query(max_length=300)] = "",
        limit: Annotated[int, Query(ge=1, le=50)] = 10,
        offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
        language: str | None = None,
    ) -> dict:
        selected_language = language if language in _ALLOWED_LANGUAGES else None
        response = engine.search(q, limit=limit, offset=offset, language=selected_language)
        return {
            "query": response.query,
            "total": response.total,
            "limit": response.limit,
            "offset": response.offset,
            "suggestion": response.suggestion,
            "results": [
                {
                    "page_id": item.page_id,
                    "url": item.url,
                    "title": item.title,
                    "description": item.description,
                    "snippet": item.snippet,
                    "language": item.language,
                    "published_at": item.published_at,
                    "content_type": item.content_type,
                    "score": item.score,
                }
                for item in response.results
            ],
        }

    @app.get("/api/suggest")
    def api_suggest(
        q: Annotated[str, Query(min_length=2, max_length=120)],
        limit: Annotated[int, Query(ge=1, le=20)] = 8,
    ) -> dict:
        return {"query": q, "suggestions": engine.suggest(q, limit=limit)}

    @app.get("/search", response_class=HTMLResponse)
    def search_page(
        request: Request,
        q: Annotated[str, Query(max_length=300)] = "",
        page: Annotated[int, Query(ge=1, le=10_000)] = 1,
        language: str | None = None,
    ) -> HTMLResponse:
        selected_language = language if language in _ALLOWED_LANGUAGES else None
        limit = 10
        offset = (page - 1) * limit
        response = engine.search(q, limit=limit, offset=offset, language=selected_language)
        pages = max(1, (response.total + limit - 1) // limit)
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "request": request,
                "query": q,
                "response": response,
                "page": page,
                "pages": pages,
                "language": selected_language or "",
                "highlight": safe_highlighted_snippet,
            },
        )

    return app


app = create_app()
