import sqlite3

import pytest

from easysearch.db.database import initialize_database
from easysearch.query.operators import parse_search_operators
from easysearch.query.search import SearchEngine, build_match_query


@pytest.fixture
def indexed_db(tmp_path):
    path = tmp_path / "search.sqlite3"
    initialize_database(path)
    connection = sqlite3.connect(path)
    pages = [
        (1, "https://example.com/uz", "O'zbekiston yangiliklari",
         "Bugungi yangiliklar", "uz-Latn", "O'zbekiston va Toshkent haqida yangiliklar", "2026-01-15"),
        (2, "https://example.com/ru", "Новости Узбекистана",
         "Последние новости", "ru", "Новости Узбекистана и Ташкента", "2025-06-01"),
        (3, "https://example.com/en", "Python search engine",
         "Search with SQLite", "en", "A classic search engine using SQLite FTS5", "2026-05-20"),
        (4, "https://archive.example.net/news", "Yangiliklar arxivi",
         "Eski yangiliklar", "uz-Latn", "Yangiliklar arxivi", "2025-04-10"),
    ]
    for page_id, url, title, description, language, body, published_at in pages:
        domain = url.split("/")[2]
        connection.execute(
            """INSERT INTO pages(page_id,url,domain,title,description,language,
               body,clean_text,content_hash,indexed_at,published_at)
               VALUES(?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,?)""",
            (page_id, url, domain, title, description, language,
             body, title + " " + body, str(page_id), published_at),
        )
        connection.execute(
            "INSERT INTO pages_fts(rowid,title,headings,body,url) VALUES(?,?,?,?,?)",
            (page_id, title, "", body, url),
        )
    connection.commit()
    connection.close()
    return path


def test_match_query_quotes_operators_and_builds_variants():
    query = build_match_query("O'zbekiston OR " + chr(34) + "yangiliklari" + chr(34))
    assert " OR " in query
    assert "o'zbekiston" in query
    assert "ўзбекистон" in query


def test_match_query_includes_stemmed_form():
    query = build_match_query("O'zbekiston OR " + chr(34) + "yangiliklari" + chr(34))
    assert '"kitob"' in query


def test_search_returns_bm25_ranked_results(indexed_db):
    response = SearchEngine(indexed_db).search("O'zbekiston yangiliklari")
    assert response.total >= 1
    assert response.results
    assert response.results[0].url == "https://example.com/uz"
    assert "<mark>" in response.results[0].snippet


def test_cyrillic_query_finds_latin_page(indexed_db):
    response = SearchEngine(indexed_db).search("Ўзбекистон янгиликлари")
    assert any(result.page_id == 1 for result in response.results)


def test_language_filter_and_pagination(indexed_db):
    engine = SearchEngine(indexed_db)
    response = engine.search("search", language="en", limit=1, offset=0)
    assert response.total == 1
    assert len(response.results) == 1
    assert response.results[0].language == "en"


def test_empty_and_punctuation_queries_return_no_results(indexed_db):
    engine = SearchEngine(indexed_db)
    assert engine.search("   ").total == 0
    assert engine.search("!!!").total == 0


def test_limit_is_capped(indexed_db):
    response = SearchEngine(indexed_db, max_limit=5).search("news", limit=500)
    assert response.limit == 5


def test_search_cache_reuses_response(indexed_db):
    engine = SearchEngine(indexed_db)
    first = engine.search("Python search")
    second = engine.search("Python search")
    assert first is second
    assert len(engine._cache) == 1


def test_search_cache_is_separated_by_language(indexed_db):
    engine = SearchEngine(indexed_db)
    all_languages = engine.search("search")
    english_only = engine.search("search", language="en")
    assert all_languages.total >= english_only.total
    assert all_languages is not english_only


def test_search_cache_expires(indexed_db):
    engine = SearchEngine(indexed_db)
    engine._cache_ttl = -1
    first = engine.search("Python search")
    second = engine.search("Python search")
    assert first is not second


def test_search_cache_is_bounded(indexed_db):
    engine = SearchEngine(indexed_db)
    engine._cache_max_entries = 2
    for query in ("Python", "search", "SQLite"):
        engine.search(query)
    assert len(engine._cache) <= 2


def test_operator_parser_extracts_filters_and_exclusions():
    parsed = parse_search_operators('"exact phrase" python -sqlite site:example.com lang:en before:2026-12-01 after:2025-01-01')
    assert parsed.phrases == ("exact phrase",)
    assert parsed.text == "python"
    assert parsed.excluded == ("sqlite",)
    assert parsed.site == "example.com"
    assert parsed.language == "en"
    assert parsed.before == "2026-12-01"
    assert parsed.after == "2025-01-01"


def test_site_operator_filters_domain(indexed_db):
    response = SearchEngine(indexed_db).search("Python site:example.com")
    assert response.total == 1
    assert response.results[0].page_id == 3


def test_language_operator_filters_language(indexed_db):
    response = SearchEngine(indexed_db).search("search lang:en")
    assert response.total == 1
    assert response.results[0].language == "en"


def test_exclusion_operator_removes_matching_documents(indexed_db):
    response = SearchEngine(indexed_db).search("Python -SQLite")
    assert response.total == 0


def test_exact_phrase_operator_requires_adjacent_phrase(indexed_db):
    response = SearchEngine(indexed_db).search('"Python search"')
    assert response.total == 1
    assert response.results[0].page_id == 3


def test_date_operators_filter_published_dates(indexed_db):
    before = SearchEngine(indexed_db).search("yangiliklar before:2026-01-01")
    after = SearchEngine(indexed_db).search("yangiliklar after:2026-01-01")
    assert before.total == 1
    assert after.total == 1
    assert before.results[0].page_id == 4
    assert after.results[0].page_id == 1
