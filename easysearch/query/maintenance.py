"""Low-risk FTS5 maintenance helpers for a local EasySearch database."""
from __future__ import annotations
import argparse
from easysearch.db.database import get_connection, initialize_database


def optimize(database_path=None) -> None:
    """Merge FTS5 index segments and refresh SQLite query planner statistics."""
    initialize_database(database_path)
    connection = get_connection(database_path)
    try:
        connection.execute("INSERT INTO pages_fts(pages_fts) VALUES('optimize')")
        connection.execute("PRAGMA optimize")
        connection.commit()
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Optimize the EasySearch FTS5 index.")
    parser.add_argument("--database", default=None, help="Optional SQLite database path")
    args = parser.parse_args()
    optimize(args.database)


if __name__ == "__main__":
    main()
