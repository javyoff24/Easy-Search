from easysearch.db.database import get_connection, initialize_database
from easysearch.indexer import pipeline
from easysearch.indexer.pipeline import PageIndexer


def test_failed_parse_remains_pending_and_is_not_searchable(tmp_path, monkeypatch):
    db = tmp_path / "failed.sqlite3"
    initialize_database(db)
    connection = get_connection(db)
    connection.execute(
        "INSERT INTO pages(url,domain,content_hash,raw_html) VALUES(?,?,?,?)",
        ("https://example.com/bad", "example.com", "hash", "<html>bad</html>"),
    )
    connection.commit()
    connection.close()

    def broken_parser(*_args, **_kwargs):
        raise RuntimeError("synthetic parser failure")

    monkeypatch.setattr(pipeline, "parse_html", broken_parser)
    stats = PageIndexer(db).index_pending()
    assert stats.failed == 1

    connection = get_connection(db)
    try:
        row = connection.execute(
            "SELECT indexed_at,index_error,index_attempts FROM pages"
        ).fetchone()
        assert row["indexed_at"] is None
        assert "synthetic parser failure" in row["index_error"]
        assert row["index_attempts"] == 1
        assert connection.execute("SELECT COUNT(*) FROM pages_fts").fetchone()[0] == 0
    finally:
        connection.close()


def test_recovers_legacy_false_indexed_row(tmp_path):
    db = tmp_path / "legacy.sqlite3"
    initialize_database(db)
    connection = get_connection(db)
    connection.execute(
        """INSERT INTO pages(url,domain,content_hash,raw_html,indexed_at)
           VALUES(?,?,?,?,CURRENT_TIMESTAMP)""",
        ("https://example.com/legacy", "example.com", "hash",
         "<html><head><title>Legacy searchable article</title></head>"
         "<body><main>Search indexing recovery content.</main></body></html>"),
    )
    connection.commit()
    connection.close()

    stats = PageIndexer(db).index_pending()
    assert stats.processed == 1
    assert stats.indexed == 1
    connection = get_connection(db)
    try:
        assert connection.execute("SELECT COUNT(*) FROM pages_fts").fetchone()[0] == 1
    finally:
        connection.close()
