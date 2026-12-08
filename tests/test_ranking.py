import sqlite3

from easysearch.db.database import initialize_database
from easysearch.ranking.pagerank import calculate_pagerank
from easysearch.ranking.scorer import (
    Candidate, description_match_score, diversify_by_domain, exact_phrase_score,
    score_candidates, title_match_score, url_match_score,
)


def _candidate(page_id, url, title, rank, pagerank=0.0, description=""):
    return Candidate(page_id, url, title, description, "", "en", None, rank, pagerank)


def test_title_match_score():
    assert title_match_score("python search", "Python search engine") == 1.0
    assert title_match_score("python database", "Python search engine") == 0.5


def test_description_and_url_match_scores():
    assert description_match_score("python search", "A guide to Python search") == 1.0
    assert description_match_score("python database", "Python search engine") == 0.5
    assert url_match_score("python search", "https://python.org/search-guide") == 1.0
    assert url_match_score("python database", "https://python.org/search") == 0.5


def test_field_signals_improve_relevant_candidate_order():
    weak = _candidate(1, "https://example.org/docs", "General guide", -2.0,
                      description="A general reference")
    strong = _candidate(2, "https://python.org/python-search", "Python search",
                        -2.0, description="A guide to Python search")
    scored = score_candidates("python search", [weak, strong])
    assert scored[0].candidate.page_id == 2


def test_score_combines_bm25_pagerank_and_title():
    items = [
        _candidate(1, "https://a.example/1", "python", -3.0, 0.01),
        _candidate(2, "https://b.example/2", "other", -1.0, 0.10),
    ]
    scored = score_candidates("python", items)
    assert scored[0].candidate.page_id == 1
    assert 0 <= scored[0].score <= 1


def test_bm25_calibration_is_not_destroyed_by_one_outlier():
    items = [
        _candidate(1, "https://a.example/1", "alpha", -10.0),
        _candidate(2, "https://b.example/2", "beta", -9.0),
        _candidate(3, "https://c.example/3", "gamma", -8.0),
        _candidate(4, "https://d.example/4", "delta", -1000.0),
    ]
    scored = score_candidates("unmatched", items, pagerank_weight=0, title_weight=0,
                              description_weight=0, url_weight=0,
                              exact_phrase_weight=0)
    by_id = {row.candidate.page_id: row.score for row in scored}
    assert by_id[4] == 1.0
    assert by_id[1] > by_id[2] > by_id[3] > 0.0


def test_exact_phrase_boost_is_deterministic():
    phrase = _candidate(1, "https://a.example/", "A guide to classic search",
                        -2.0, description="Search systems")
    loose = _candidate(2, "https://b.example/", "Classic systems guide",
                       -2.0, description="Search engines explained")
    assert exact_phrase_score("classic search", phrase) == 1.0
    assert exact_phrase_score("classic search", loose) == 0.0
    scored = score_candidates("classic search", [loose, phrase])
    assert scored[0].candidate.page_id == 1


def test_domain_diversity_cap():
    items = [
        _candidate(1, "https://same.example/1", "a", -3),
        _candidate(2, "https://same.example/2", "b", -2),
        _candidate(3, "https://other.example/3", "c", -1),
    ]
    scored = score_candidates("a", items)
    diverse = diversify_by_domain(scored, max_per_domain=1)
    assert len(diverse) == 2
    assert diverse[0].candidate.page_id == 1


def test_pagerank_persists_link_graph_scores(tmp_path):
    path = tmp_path / "rank.sqlite3"
    initialize_database(path)
    db = sqlite3.connect(path)
    for page_id in (1, 2, 3):
        db.execute(
            """INSERT INTO pages(page_id,url,domain,content_hash,indexed_at)
               VALUES(?,?,?,?,CURRENT_TIMESTAMP)""",
            (page_id, f"https://example{page_id}.com/", f"example{page_id}.com", str(page_id)),
        )
    db.execute("INSERT INTO links(source_page_id,target_url,target_page_id) VALUES(1,'https://example2.com/',2)")
    db.execute("INSERT INTO links(source_page_id,target_url,target_page_id) VALUES(3,'https://example2.com/',2)")
    db.commit()
    db.close()

    stats = calculate_pagerank(path)
    assert stats.nodes == 3
    assert stats.edges == 2
    db = sqlite3.connect(path)
    scores = dict(db.execute("SELECT page_id,pagerank FROM pages"))
    db.close()
    assert scores[2] > scores[1]
    assert scores[2] > scores[3]
