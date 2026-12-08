import sqlite3

import pytest

from easysearch.db.database import initialize_database
from easysearch.query.search import SearchEngine, build_match_query


@pytest.fixture
def indexed_db(tmp_path):
    path = tmp_path / "search.sqlite3"
    initialize_database(path)
    connection = sqlite3.connect(path)
    pages = [
        (1, "https://example.com/uz", "O'zbekiston yangiliklari",
         "Bugungi yangiliklar", "uz-Latn", "O'zbekiston va Toshkent haqida yangiliklar"),
        (2, "https://example.com/ru", "Новости Узбекистана",
         "Последние новости", "ru", "Новости Узбекистана и Ташкента"),
        (3, "https://example.com/en", "Python search engine",
         "Search with SQLite", "en", "A classic search engine using SQLite FTS5"),
    ]
    for page_id, url, title, description, language, body in pages:
        connection.execute(
            """INSERT INTO pages(page_id,url,domain,title,description,language,
               body,clean_text,content_hash,indexed_at)
               VALUES(?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)""",
            (page_id, url, "example.com", title, description, language,
             body, title + " " + body, str(page_id)),
        )
        connection.execute(
            "INSERT INTO pages_fts(rowid,title,headings,body,url) VALUES(?,?,?,?,?)",
            (page_id, title, "", body, url),
        )
    connection.commit()
    connection.close()
    return path


def test_match_query_quotes_operators_and_builds_variants():
    query = build_match_query("O'zbekiston OR \"yangiliklari\"")
    assert " OR " in query
    assert "o'zbekiston" in query
    assert "ўзбекистон" in query


def test_match_query_includes_stemmed_form():
    query = build_match_query("kitoblar")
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
