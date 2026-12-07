from fastapi.testclient import TestClient
from easysearch.web.app import create_app


def test_suggest_endpoint_rejects_too_short_prefix(tmp_path):
    client = TestClient(create_app(tmp_path / "suggest.sqlite3"))
    assert client.get("/api/suggest?q=a").status_code == 422


def test_suggest_endpoint_returns_empty_list_for_unknown_prefix(tmp_path):
    client = TestClient(create_app(tmp_path / "suggest.sqlite3"))
    response = client.get("/api/suggest?q=zzzz")
    assert response.status_code == 200
    assert response.json()["suggestions"] == []
