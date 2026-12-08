import sqlite3
from easysearch.db.database import initialize_database
from easysearch.query.search import SearchEngine
from easysearch.query.spell import autocomplete, correct_query


def vocabulary_db(tmp_path):
    path = tmp_path / "vocabulary.sqlite3"
    initialize_database(path)
    connection = sqlite3.connect(path)
    connection.execute(
        """INSERT INTO pages(page_id,url,domain,title,body,clean_text,content_hash)
           VALUES(1,'https://example.com','example.com','O‘zbekiston yangiliklari',
                  'O‘zbekiston yangiliklari haqida','O‘zbekiston yangiliklari haqida','one')"""
    )
    connection.execute(
        "INSERT INTO pages_fts(rowid,title,headings,body,url) VALUES(1,?,?,?,?)",
        ("O‘zbekiston yangiliklari", "", "O‘zbekiston yangiliklari haqida", "https://example.com"),
    )
    connection.commit()
    connection.close()
    return path


def test_autocomplete_uses_indexed_vocabulary(tmp_path):
    connection = sqlite3.connect(vocabulary_db(tmp_path))
    try:
        assert "yangiliklari" in autocomplete(connection, "yang", 8)
    finally:
        connection.close()


def test_spelling_correction_uses_local_vocabulary(tmp_path):
    connection = sqlite3.connect(vocabulary_db(tmp_path))
    try:
        assert correct_query(connection, "yangiliklar") == "yangiliklari"
    finally:
        connection.close()


def test_search_retries_a_corrected_query(tmp_path):
    response = SearchEngine(vocabulary_db(tmp_path)).search("yangiliklarii")
    assert response.total == 1
    assert response.suggestion == "yangiliklari"
    assert response.results[0].page_id == 1


def test_spelling_correction_can_fix_first_character(tmp_path):
    connection = sqlite3.connect(vocabulary_db(tmp_path))
    try:
        assert correct_query(connection, "xangiliklari") == "yangiliklari"
    finally:
        connection.close()


def test_short_words_are_not_autocorrected(tmp_path):
    response = SearchEngine(vocabulary_db(tmp_path)).search("yo")
    assert response.suggestion is None
