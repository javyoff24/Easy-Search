from fastapi.testclient import TestClient

from easysearch.web.app import create_app, safe_highlighted_snippet


def test_highlighter_escapes_untrusted_html():
    rendered = str(safe_highlighted_snippet("<script>alert(1)</script> <mark>safe</mark>"))
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "<mark>safe</mark>" in rendered


def test_home_redirects_to_search(tmp_path):
    client = TestClient(create_app(tmp_path / "web.sqlite3"))
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/search"


def test_search_page_renders_empty_query(tmp_path):
    client = TestClient(create_app(tmp_path / "web.sqlite3"))
    response = client.get("/search")
    assert response.status_code == 200
    assert "EasySearch" in response.text
    assert "What are you looking for?" in response.text
    assert 'placeholder="Search..."' in response.text
    assert "BM25" not in response.text
    assert "PageRank" not in response.text
    assert "Operators:" not in response.text


def test_api_returns_empty_results_for_blank_query(tmp_path):
    client = TestClient(create_app(tmp_path / "web.sqlite3"))
    response = client.get("/api/search")
    assert response.status_code == 200
    assert response.json()["results"] == []
    assert response.json()["total"] == 0


def test_api_validates_pagination(tmp_path):
    client = TestClient(create_app(tmp_path / "web.sqlite3"))
    assert client.get("/api/search?limit=1000").status_code == 422
