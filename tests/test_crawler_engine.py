from easysearch.config import CrawlerConfig
from easysearch.crawler.engine import AsyncCrawler
from easysearch.db.database import get_connection, initialize_database


def test_extract_links_normalizes_and_respects_allowlist(tmp_path):
    db = tmp_path / "extract.sqlite3"
    crawler = AsyncCrawler(
        CrawlerConfig(allowed_domains=("example.com",), max_depth=2),
        database_path=db,
    )
    html = """
    <html><body>
      <a href="/about?utm_source=test">About</a>
      <a href="https://other.example.net/">Outside</a>
      <a href="javascript:alert(1)">Bad</a>
      <a href="/about?utm_source=another">Duplicate normalized URL</a>
    </body></html>
    """
    links = crawler._extract_links("https://example.com/", html, 0)
    assert links == [("https://example.com/about", "About")]


def test_link_extraction_has_per_page_limit(tmp_path):
    crawler = AsyncCrawler(
        CrawlerConfig(allowed_domains=("example.com",), max_depth=2, max_links_per_page=2),
        database_path=tmp_path / "links.sqlite3",
    )
    html = "".join(f'<a href="/{i}">Link {i}</a>' for i in range(10))
    assert len(crawler._extract_links("https://example.com/", html, 0)) == 2


def test_store_page_persists_raw_html(tmp_path):
    db = tmp_path / "pages.sqlite3"
    initialize_database(db)
    crawler = AsyncCrawler(CrawlerConfig(), database_path=db)
    html = "<html><title>Example</title></html>"
    page_id = crawler._store_page("https://example.com/", 0, 200, html)

    connection = get_connection(db)
    try:
        row = connection.execute(
            "SELECT page_id, raw_html, status_code FROM pages WHERE url = ?",
            ("https://example.com/",),
        ).fetchone()
    finally:
        connection.close()

    assert row["page_id"] == page_id
    assert row["raw_html"] == html
    assert row["status_code"] == 200



def test_empty_allowlist_discovers_external_websites(tmp_path):
    crawler = AsyncCrawler(
        CrawlerConfig(allowed_domains=(), max_depth=2),
        database_path=tmp_path / "global-web.sqlite3",
    )
    html = """
    <html><body>
      <a href="https://wikipedia.org/">Wikipedia</a>
      <a href="https://www.bbc.com/news">BBC</a>
      <a href="https://www.example.net/article">Another site</a>
    </body></html>
    """
    links = crawler._extract_links("https://seed.example/", html, 0)
    assert {url for url, _ in links} == {
        "https://wikipedia.org/",
        "https://www.bbc.com/news",
        "https://www.example.net/article",
    }
