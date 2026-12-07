"""FastAPI application for the EasySearch web interface."""
from __future__ import annotations

import html
import re
import sqlite3
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from easysearch.db.database import get_connection
from easysearch.query.search import SearchEngine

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
    app = FastAPI(title="EasySearch", version="0.7.0")
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")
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
