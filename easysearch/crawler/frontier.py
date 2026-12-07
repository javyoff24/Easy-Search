"""SQLite-backed persistent crawl frontier with queue backpressure."""
from __future__ import annotations

import logging
import sqlite3
import time

from easysearch.db.database import get_connection

logger = logging.getLogger(__name__)


class Frontier:
    def __init__(self, database_path=None):
        self.database_path = database_path

    def enqueue(self, url: str, depth: int, discovered_from: str | None = None,
                priority: float = 0.0, max_queued: int | None = None) -> bool:
        connection = get_connection(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            if max_queued is not None:
                pending = connection.execute(
                    "SELECT COUNT(*) FROM crawl_queue WHERE status IN ('queued','fetching')"
                ).fetchone()[0]
                if pending >= max_queued:
                    connection.rollback()
                    return False
            cursor = connection.execute(
                """INSERT OR IGNORE INTO crawl_queue(url, priority, depth, discovered_from)
                   VALUES(?, ?, ?, ?)""", (url, priority, depth, discovered_from)
            )
            connection.commit()
            return cursor.rowcount > 0
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def enqueue_many(self, items: list[tuple[str, int, str | None]],
                     max_queued: int | None = None) -> int:
        """Insert a batch atomically, stopping at the configured pending-queue cap."""
        if not items:
            return 0
        connection = get_connection(self.database_path)
        added = 0
        try:
            connection.execute("BEGIN IMMEDIATE")
            remaining = None
            if max_queued is not None:
                queued = int(connection.execute(
                    "SELECT COUNT(*) FROM crawl_queue WHERE status IN ('queued','fetching')"
                ).fetchone()[0])
                remaining = max(0, max_queued - queued)
            for url, depth, source in items:
                if remaining is not None and remaining <= 0:
                    break
                cursor = connection.execute(
                    """INSERT OR IGNORE INTO crawl_queue(url, depth, discovered_from)
                       VALUES(?, ?, ?)""",
                    (url, depth, source),
                )
                if cursor.rowcount:
                    added += 1
                    if remaining is not None:
                        remaining -= 1
            connection.commit()
            return added
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def claim(self, max_depth: int, max_pages: int) -> sqlite3.Row | None:
        """Atomically claim one due URL, respecting the overall page budget."""
        connection = get_connection(self.database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            done = connection.execute(
                "SELECT COUNT(*) FROM crawl_queue WHERE status='done'"
            ).fetchone()[0]
            fetching = connection.execute(
                "SELECT COUNT(*) FROM crawl_queue WHERE status='fetching'"
            ).fetchone()[0]
            if done >= max_pages:
                connection.execute("UPDATE crawl_queue SET status='skipped', last_error='Maximum page limit reached' WHERE status='queued'")
                connection.commit()
                return None
            if done + fetching >= max_pages:
                connection.commit()
                return None
            connection.execute(
                "UPDATE crawl_queue SET status='skipped', last_error='Maximum crawl depth exceeded' WHERE status='queued' AND depth > ?",
                (max_depth,),
            )
            row = connection.execute(
                """SELECT queue_id, url, depth, attempts FROM crawl_queue
                   WHERE status='queued' AND next_fetch_at <= ? AND depth <= ?
                   ORDER BY priority DESC, queue_id ASC LIMIT 1""",
                (time.time(), max_depth),
            ).fetchone()
            if row:
                connection.execute(
                    "UPDATE crawl_queue SET status='fetching', attempts=attempts+1, updated_at=CURRENT_TIMESTAMP WHERE queue_id=?",
                    (row["queue_id"],),
                )
            connection.commit()
            return row
        finally:
            connection.close()

    def finish(self, queue_id: int, status: str, error: str | None = None,
               retry_at: float | None = None) -> None:
        connection = get_connection(self.database_path)
        try:
            if status == "queued":
                connection.execute(
                    """UPDATE crawl_queue SET status='queued', next_fetch_at=?, last_error=?,
                       updated_at=CURRENT_TIMESTAMP WHERE queue_id=?""",
                    (retry_at or time.time(), (error or "")[:1000], queue_id),
                )
            else:
                connection.execute(
                    """UPDATE crawl_queue SET status=?, last_error=?, updated_at=CURRENT_TIMESTAMP
                       WHERE queue_id=?""",
                    (status, (error or "")[:1000] or None, queue_id),
                )
            connection.commit()
        finally:
            connection.close()

    def recover_interrupted(self) -> int:
        connection = get_connection(self.database_path)
        try:
            cursor = connection.execute(
                """UPDATE crawl_queue SET status='queued', next_fetch_at=0,
                   last_error='Recovered after interrupted crawl', updated_at=CURRENT_TIMESTAMP
                   WHERE status='fetching'"""
            )
            connection.commit()
            return cursor.rowcount
        finally:
            connection.close()

    def queued_count(self) -> int:
        connection = get_connection(self.database_path)
        try:
            return int(connection.execute(
                "SELECT COUNT(*) FROM crawl_queue WHERE status='queued'"
            ).fetchone()[0])
        finally:
            connection.close()

    def status_counts(self) -> dict[str, int]:
        """Return queue counts for monitoring without loading queue rows."""
        connection = get_connection(self.database_path)
        try:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS total FROM crawl_queue GROUP BY status"
            ).fetchall()
            return {row["status"]: int(row["total"]) for row in rows}
        finally:
            connection.close()
