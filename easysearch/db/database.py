"""SQLite connection and schema initialization helpers."""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from easysearch.config import config

logger = logging.getLogger(__name__)
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(database_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys and concurrency settings."""
    raw_path = str(database_path if database_path is not None else config.database_path)
    if raw_path != ":memory:":
        Path(raw_path).expanduser().parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        raw_path,
        timeout=30.0,
        isolation_level="DEFERRED",
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 30000")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


def initialize_database(database_path: Path | str | None = None) -> None:
    """Create or migrate the EasySearch schema; fail clearly if this SQLite lacks FTS5."""
    connection = connect(database_path)
    try:
        if str(database_path if database_path is not None else config.database_path) != ":memory:":
            connection.execute("PRAGMA journal_mode = WAL")
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        try:
            connection.executescript(schema)
        except sqlite3.OperationalError as exc:
            message = str(exc).lower()
            if "fts5" in message or "no such module" in message:
                raise RuntimeError(
                    "This Python SQLite build does not include FTS5. "
                    "Use Python linked against an SQLite build with FTS5 enabled."
                ) from exc
            raise
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(pages)")}
        if "raw_html" not in columns:
            connection.execute("ALTER TABLE pages ADD COLUMN raw_html TEXT NOT NULL DEFAULT ''")
        if "raw_content" not in columns:
            connection.execute("ALTER TABLE pages ADD COLUMN raw_content BLOB")
        if "content_type" not in columns:
            connection.execute("ALTER TABLE pages ADD COLUMN content_type TEXT NOT NULL DEFAULT 'text/html'")
        if "duplicate_of_page_id" not in columns:
            connection.execute("ALTER TABLE pages ADD COLUMN duplicate_of_page_id INTEGER REFERENCES pages(page_id) ON DELETE SET NULL")
        if "indexed_at" not in columns:
            connection.execute("ALTER TABLE pages ADD COLUMN indexed_at TEXT")
        if "index_error" not in columns:
            connection.execute("ALTER TABLE pages ADD COLUMN index_error TEXT")
        if "index_attempts" not in columns:
            connection.execute("ALTER TABLE pages ADD COLUMN index_attempts INTEGER NOT NULL DEFAULT 0")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_pages_indexed_at ON pages(indexed_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_pages_duplicate ON pages(duplicate_of_page_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_pages_search_filter ON pages(duplicate_of_page_id, language, page_id)")
        connection.execute("UPDATE schema_version SET version = 4")
        connection.commit()
        logger.info("EasySearch database initialized at %s", database_path or config.database_path)
    finally:
        connection.close()


def get_connection(database_path: Path | str | None = None) -> sqlite3.Connection:
    """Return a new connection for a crawler, indexer, or web request."""
    return connect(database_path)
