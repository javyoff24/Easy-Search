from fastapi.testclient import TestClient

from easysearch.web.app import create_app


def test_api_has_no_artificial_request_rate_limit(tmp_path):
    client = TestClient(create_app(tmp_path / "no-rate-limit.sqlite3"))
    for _ in range(5):
        response = client.get("/api/search?q=hello")
        assert response.status_code == 200
        assert "x-ratelimit-limit" not in response.headers
        assert "retry-after" not in response.headers


def test_security_headers_and_api_no_store(tmp_path):
    client = TestClient(create_app(tmp_path / "security.sqlite3"))
    response = client.get("/api/search")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["cache-control"] == "no-store"
