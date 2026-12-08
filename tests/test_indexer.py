from easysearch.db.database import get_connection, initialize_database
from easysearch.indexer.pipeline import PageIndexer

def test_indexer_indexes_and_deduplicates_content(tmp_path):
    db = tmp_path / "indexer.sqlite3"
    initialize_database(db)
    connection = get_connection(db)
    html = """<html><head><title>O‘zbekiston yangiliklari</title></head>
    <body><main><h1>O‘zbekiston haqida</h1><p>Bu yangi maqola va muhim yangiliklar haqida.</p></main></body></html>"""
    connection.executemany("""INSERT INTO pages(url,domain,content_hash,raw_html)
        VALUES(?, 'example.com', 'pending', ?)""",
        [("https://example.com/one", html), ("https://example.com/two", html)])
    connection.commit()
    connection.close()
    stats = PageIndexer(db).index_pending()
    assert stats.processed == 2
    assert stats.indexed == 1
    assert stats.duplicates == 1
    connection = get_connection(db)
    try:
        rows = connection.execute("SELECT page_id,duplicate_of_page_id FROM pages ORDER BY page_id").fetchall()
        count = connection.execute("SELECT COUNT(*) FROM pages_fts").fetchone()[0]
        assert rows[0]["duplicate_of_page_id"] is None
        assert rows[1]["duplicate_of_page_id"] == rows[0]["page_id"]
        assert count == 1
        stem_count = connection.execute(
            "SELECT COUNT(*) FROM pages_fts WHERE pages_fts MATCH 'yangilik'"
        ).fetchone()[0]
        assert stem_count == 1
        match_count = connection.execute(
            "SELECT COUNT(*) FROM pages_fts WHERE pages_fts MATCH 'yangiliklar'"
        ).fetchone()[0]
        assert match_count == 1
    finally:
        connection.close()

def test_index_pending_is_idempotent(tmp_path):
    db = tmp_path / "idempotent.sqlite3"
    initialize_database(db)
    connection = get_connection(db)
    connection.execute("""INSERT INTO pages(url,domain,content_hash,raw_html)
        VALUES(?,?,?,?)""", ("https://example.com/", "example.com", "pending",
        "<html><title>English article</title><body><main>This is a useful article about search engines.</main></body></html>"))
    connection.commit()
    connection.close()
    indexer = PageIndexer(db)
    assert indexer.index_pending().processed == 1
    assert indexer.index_pending().processed == 0
