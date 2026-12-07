from easysearch.crawler.url import is_allowed_domain, normalize_url, registrable_domain


def test_normalize_url_resolves_relative_and_removes_tracking():
    assert normalize_url("../news?utm_source=x&id=2#top", "https://Example.com/a/b") == "https://example.com/news?id=2"


def test_normalize_url_rejects_non_http_and_credentials():
    assert normalize_url("javascript:alert(1)") is None
    assert normalize_url("https://user:pass@example.com/") is None


def test_normalize_url_rejects_local_hosts_and_private_ip():
    assert normalize_url("http://localhost/admin") is None
    assert normalize_url("http://127.0.0.1/") is None
    assert normalize_url("http://192.168.1.10/") is None


def test_domain_allowlist_matches_subdomains_only():
    assert is_allowed_domain("news.example.com", ("example.com",))
    assert not is_allowed_domain("notexample.com", ("example.com",))


def test_registrable_domain():
    assert registrable_domain("news.example.com") == "example.com"
