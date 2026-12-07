from easysearch.db.database import initialize_database
from easysearch.crawler.frontier import Frontier


def test_frontier_persists_and_recovers(tmp_path):
    db = tmp_path / "crawler.sqlite3"
    initialize_database(db)
    frontier = Frontier(db)
    assert frontier.enqueue("https://example.com/", 0)
    assert not frontier.enqueue("https://example.com/", 0)
    item = frontier.claim(max_depth=2, max_pages=10)
    assert item["url"] == "https://example.com/"
    assert frontier.recover_interrupted() == 1
    assert frontier.claim(max_depth=2, max_pages=10)["url"] == "https://example.com/"


def test_page_limit_reserves_slots_but_releases_failed_fetches(tmp_path):
    db = tmp_path / "budget.sqlite3"
    initialize_database(db)
    frontier = Frontier(db)
    frontier.enqueue("https://example.com/one", 0)
    frontier.enqueue("https://example.com/two", 0)

    first = frontier.claim(max_depth=2, max_pages=1)
    assert first is not None
    assert frontier.claim(max_depth=2, max_pages=1) is None

    frontier.finish(first["queue_id"], "failed", "temporary error")
    second = frontier.claim(max_depth=2, max_pages=1)
    assert second is not None
    assert second["url"] == "https://example.com/two"


def test_frontier_applies_queue_backpressure_atomically(tmp_path):
    db = tmp_path / "bounded.sqlite3"
    initialize_database(db)
    frontier = Frontier(db)
    items = [(f"https://example.com/{i}", 1, "https://example.com/") for i in range(8)]
    assert frontier.enqueue_many(items, max_queued=3) == 3
    assert frontier.queued_count() == 3
    assert frontier.status_counts() == {"queued": 3}
    # Duplicate URLs do not consume additional queue capacity.
    assert frontier.enqueue_many(items[:2], max_queued=3) == 0
    assert frontier.queued_count() == 3
