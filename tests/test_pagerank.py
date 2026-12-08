from easysearch.db.database import get_connection, initialize_database
from easysearch.ranking.pagerank import calculate_pagerank, _pagerank


def test_pagerank_is_normalized_and_rewards_incoming_links():
    scores = _pagerank(
        page_ids=[1, 2, 3],
        edges=[(1, 2), (3, 2)],
        damping=0.85,
        max_iterations=100,
        tolerance=1e-10,
    )
    assert abs(sum(scores.values()) - 1.0) < 1e-8
    assert scores[2] > scores[1]
    assert scores[2] > scores[3]


def test_pagerank_handles_empty_graph():
    assert _pagerank([], [], 0.85, 100, 1e-8) == {}


def test_calculate_pagerank_persists_scores_without_optional_numeric_packages(tmp_path):
    db = tmp_path / "pagerank.sqlite3"
    initialize_database(db)
    connection = get_connection(db)
    try:
        for url in (
            "https://example.com/a",
            "https://example.com/b",
            "https://example.com/c",
        ):
            connection.execute(
                """INSERT INTO pages(url, domain, content_hash, indexed_at)
                   VALUES(?, 'example.com', ?, CURRENT_TIMESTAMP)""",
                (url, url.rsplit("/", 1)[-1]),
            )
        ids = {
            row["url"]: row["page_id"]
            for row in connection.execute("SELECT page_id,url FROM pages")
        }
        connection.execute(
            "INSERT INTO links(source_page_id,target_url,target_page_id) VALUES(?,?,?)",
            (ids["https://example.com/a"], "https://example.com/b", ids["https://example.com/b"]),
        )
        connection.execute(
            "INSERT INTO links(source_page_id,target_url,target_page_id) VALUES(?,?,?)",
            (ids["https://example.com/c"], "https://example.com/b", ids["https://example.com/b"]),
        )
        connection.commit()
    finally:
        connection.close()

    stats = calculate_pagerank(db)
    assert stats.nodes == 3
    assert stats.edges == 2
    assert stats.updated == 3

    connection = get_connection(db)
    try:
        rows = connection.execute("SELECT pagerank FROM pages").fetchall()
        assert abs(sum(row["pagerank"] for row in rows) - 1.0) < 1e-6
    finally:
        connection.close()
