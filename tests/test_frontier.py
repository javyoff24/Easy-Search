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
