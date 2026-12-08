"""Batch-oriented parser and SQLite FTS5 indexing pipeline."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from easysearch.db.database import get_connection, initialize_database
from easysearch.parser.document import parse_document
from easysearch.parser.html import parse_html

from easysearch.query.text import normalize_tokens

logger = logging.getLogger(__name__)


def _with_stem_terms(value: str, language: str) -> str:
    """Keep original text searchable and add deterministic normalized terms."""
    stems = normalize_tokens(value, language, drop_stopwords=False, stem=True)
    return (value or "") + " " + " ".join(stems)


@dataclass(frozen=True, slots=True)
class IndexStats:
    processed: int = 0
    indexed: int = 0
    duplicates: int = 0
    empty: int = 0
    failed: int = 0


class PageIndexer:
    def __init__(self, database_path=None):
        self.database_path = database_path

    def index_pending(self, batch_size: int = 100, retry_failed: bool = True) -> IndexStats:
        """Index a bounded batch; failed rows remain visible and retryable."""
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        initialize_database(self.database_path)
        connection = get_connection(self.database_path)
        processed = indexed = duplicates = empty = failed = 0
        try:
            # Reserve SQLite's single writer slot before reading the batch. This
            # avoids a WAL read-snapshot-to-write upgrade failure when the crawler
            # stores a page between the SELECT and the first FTS write.
            connection.execute("BEGIN IMMEDIATE")
            retry_clause = "" if retry_failed else "AND index_error IS NULL"
            rows = connection.execute(
                f"""SELECT page_id, url, raw_html, raw_content, content_type FROM pages
                    WHERE (raw_html <> '' OR raw_content IS NOT NULL)
                      AND (
                        indexed_at IS NULL
                        OR (
                          duplicate_of_page_id IS NULL
                          AND NOT EXISTS (
                            SELECT 1 FROM pages_fts WHERE pages_fts.rowid = pages.page_id
                          )
                        )
                      )
                      {retry_clause}
                    ORDER BY page_id LIMIT ?""", (batch_size,)
            ).fetchall()
            for row in rows:
                processed += 1
                page_id = int(row["page_id"])
                connection.execute("SAVEPOINT index_one_page")
                try:
                    payload = row["raw_content"] if row["raw_content"] is not None else (row["raw_html"] or "").encode("utf-8")
                    content_type = row["content_type"] or "text/html"
                    if content_type in {"text/html", "application/xhtml+xml"}:
                        html_text = row["raw_html"] or payload.decode("utf-8", errors="replace")
                        doc = parse_html(html_text, row["url"])
                    else:
                        doc = parse_document(payload, content_type, row["url"])
                    if not doc.clean_text:
                        connection.execute("DELETE FROM pages_fts WHERE rowid=?", (page_id,))
                        connection.execute(
                            """UPDATE pages SET duplicate_of_page_id=NULL,
                               index_error=NULL, indexed_at=CURRENT_TIMESTAMP,
                               updated_at=CURRENT_TIMESTAMP WHERE page_id=?""", (page_id,)
                        )
                        connection.execute("RELEASE index_one_page")
                        empty += 1
                        continue

                    duplicate = connection.execute(
                        """SELECT page_id FROM pages WHERE content_hash=? AND page_id<>?
                           AND duplicate_of_page_id IS NULL AND indexed_at IS NOT NULL
                           ORDER BY page_id LIMIT 1""",
                        (doc.content_hash, page_id),
                    ).fetchone()
                    duplicate_id = int(duplicate["page_id"]) if duplicate else None
                    connection.execute("DELETE FROM pages_fts WHERE rowid=?", (page_id,))
                    connection.execute(
                        """UPDATE pages SET canonical_url=?, title=?, description=?, headings=?,
                           body=?, clean_text=?, language=?, published_at=?, content_hash=?,
                           duplicate_of_page_id=?, index_error=NULL,
                           indexed_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP
                           WHERE page_id=?""",
                        (doc.canonical_url, doc.title, doc.description, doc.headings,
                         doc.body, doc.clean_text, doc.language, doc.published_at,
                         doc.content_hash, duplicate_id, page_id),
                    )
                    if duplicate_id is None:
                        connection.execute(
                            "INSERT INTO pages_fts(rowid,title,headings,body,url) VALUES(?,?,?,?,?)",
                            (page_id, _with_stem_terms(doc.title, doc.language),
                             _with_stem_terms(doc.headings, doc.language),
                             _with_stem_terms(doc.body, doc.language), doc.url),
                        )
                        indexed += 1
                    else:
                        duplicates += 1
                    connection.execute(
                        """UPDATE links SET target_page_id=(
                           SELECT page_id FROM pages WHERE pages.url=links.target_url
                           ) WHERE target_url=?""", (doc.url,)
                    )
                    connection.execute("RELEASE index_one_page")
                except Exception as exc:
                    connection.execute("ROLLBACK TO index_one_page")
                    connection.execute("RELEASE index_one_page")
                    message = f"{type(exc).__name__}: {exc}"[:1000]
                    logger.exception("Could not index page %s: %s", row["url"], message)
                    # A failed row must not be marked indexed or counted as searchable.
                    connection.execute("DELETE FROM pages_fts WHERE rowid=?", (page_id,))
                    connection.execute(
                        """UPDATE pages SET duplicate_of_page_id=NULL,
                           index_error=?, index_attempts=index_attempts+1,
                           updated_at=CURRENT_TIMESTAMP WHERE page_id=?""",
                        (message, page_id),
                    )
                    failed += 1
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return IndexStats(processed, indexed, duplicates, empty, failed)

    def reindex_all(self, batch_size: int = 100) -> IndexStats:
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        initialize_database(self.database_path)
        connection = get_connection(self.database_path)
        try:
            connection.execute("DELETE FROM pages_fts")
            connection.execute("""UPDATE pages SET title='', description='', headings='', body='',
                clean_text='', language='unknown', published_at=NULL,
                duplicate_of_page_id=NULL, indexed_at=NULL, index_error=NULL,
                index_attempts=0""")
            connection.commit()
        finally:
            connection.close()
        totals = IndexStats()
        while True:
            batch = self.index_pending(batch_size, retry_failed=False)
            totals = IndexStats(totals.processed + batch.processed,
                totals.indexed + batch.indexed, totals.duplicates + batch.duplicates,
                totals.empty + batch.empty, totals.failed + batch.failed)
            if batch.processed < batch_size:
                return totals
