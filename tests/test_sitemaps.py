from easysearch.config import CrawlerConfig
from easysearch.crawler.engine import AsyncCrawler
from easysearch.crawler.robots import RobotsManager


def test_robots_policy_extracts_sitemap_directives(tmp_path):
    manager = RobotsManager(CrawlerConfig(), tmp_path / "robots.sqlite3")
    policy = manager._parse(
        "User-agent: *\nDisallow: /private\nSitemap: https://example.com/map.xml\n",
        None,
    )
    assert policy.sitemaps == ("https://example.com/map.xml",)
    assert not policy.allows("https://example.com/private", "EasySearchBot")


def test_sitemap_discovery_can_be_disabled(tmp_path):
    crawler = AsyncCrawler(
        CrawlerConfig(max_sitemaps_per_domain=0),
        database_path=tmp_path / "disabled.sqlite3",
    )
    assert crawler.config.max_sitemaps_per_domain == 0


def test_crawler_sitemap_limits_are_configurable():
    config = CrawlerConfig(max_sitemaps_per_domain=2, max_sitemap_urls=25)
    assert config.max_sitemaps_per_domain == 2
    assert config.max_sitemap_urls == 25
