from fastapi.testclient import TestClient

from easysearch.web.app import create_app
from easysearch.web.security import SlidingWindowRateLimiter


def test_sliding_window_rate_limiter_blocks_and_expires():
    limiter = SlidingWindowRateLimiter(max_clients=2)
    assert limiter.check("client", limit=2, window_seconds=10, now=100) == (True, 1, 0)
    assert limiter.check("client", limit=2, window_seconds=10, now=101) == (True, 0, 0)
    allowed, remaining, retry = limiter.check(
        "client", limit=2, window_seconds=10, now=102
    )
    assert not allowed
    assert remaining == 0
    assert retry == 8
    assert limiter.check("client", limit=2, window_seconds=10, now=111) == (
        True, 1, 0
    )


def test_rate_limiter_bounds_client_state():
    limiter = SlidingWindowRateLimiter(max_clients=2)
    for key in ("a", "b", "c"):
        assert limiter.check(key, limit=5, window_seconds=60, now=1)[0]
    assert len(limiter._buckets) == 2


def test_api_rate_limit_returns_429_and_retry_after(tmp_path):
    app = create_app(tmp_path / "rate-limit.sqlite3")
    app.state.rate_limits["/api/search"] = (1, 60)
    client = TestClient(app)

    first = client.get("/api/search?q=hello")
    second = client.get("/api/search?q=hello")

    assert first.status_code == 200
    assert first.headers["x-ratelimit-limit"] == "1"
    assert first.headers["x-ratelimit-remaining"] == "0"
    assert second.status_code == 429
    assert int(second.headers["retry-after"]) >= 1
    assert second.json()["detail"]


def test_security_headers_and_api_no_store(tmp_path):
    client = TestClient(create_app(tmp_path / "security.sqlite3"))
    response = client.get("/api/search")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["cache-control"] == "no-store"
