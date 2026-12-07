"""Central configuration for EasySearch.

All settings have safe laptop-friendly defaults. Environment variables can
override commonly changed values. No API keys or paid services are used.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _csv_env(name: str, default: tuple[str, ...] = ()) -> tuple[str, ...]:
    """Read a comma-separated environment variable as a clean tuple."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True, slots=True)
class CrawlerConfig:
    """Politeness, concurrency, and bounded-resource settings."""
    workers: int = 20
    per_domain_delay_seconds: float = 1.0
    request_timeout_seconds: float = 20.0
    connect_timeout_seconds: float = 8.0
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0
    max_page_bytes: int = 2 * 1024 * 1024
    max_depth: int = 5
    max_pages: int = 10_000
    max_links_per_page: int = 500
    max_queued_urls: int = 100_000
    user_agent: str = (
        "EasySearchBot/0.1 (+https://example.org/easysearch-bot; "
        "contact: replace-this-with-your-contact)"
    )
    seed_urls: tuple[str, ...] = field(default_factory=tuple)
    allowed_domains: tuple[str, ...] = field(default_factory=tuple)
    request_headers: tuple[tuple[str, str], ...] = (
        ("Accept", "text/html,application/xhtml+xml"),
        ("Accept-Language", "uz,ru,en;q=0.8"),
    )

    @classmethod
    def from_env(cls) -> "CrawlerConfig":
        """Build crawler settings from environment variables."""
        return cls(
            workers=min(64, max(1, int(os.getenv("EASYSEARCH_WORKERS", "20")))),
            per_domain_delay_seconds=max(0.0, float(os.getenv("EASYSEARCH_DOMAIN_DELAY", "1.0"))),
            request_timeout_seconds=max(1.0, float(os.getenv("EASYSEARCH_REQUEST_TIMEOUT", "20"))),
            connect_timeout_seconds=max(1.0, float(os.getenv("EASYSEARCH_CONNECT_TIMEOUT", "8"))),
            max_retries=max(0, int(os.getenv("EASYSEARCH_MAX_RETRIES", "3"))),
            retry_backoff_seconds=max(0.1, float(os.getenv("EASYSEARCH_RETRY_BACKOFF", "1.0"))),
            max_page_bytes=max(1024, int(os.getenv("EASYSEARCH_MAX_PAGE_BYTES", str(2 * 1024 * 1024)))),
            max_depth=max(0, int(os.getenv("EASYSEARCH_MAX_DEPTH", "5"))),
            max_pages=max(1, int(os.getenv("EASYSEARCH_MAX_PAGES", "10000"))),
            max_links_per_page=max(1, int(os.getenv("EASYSEARCH_MAX_LINKS_PER_PAGE", "500"))),
            max_queued_urls=max(1, int(os.getenv("EASYSEARCH_MAX_QUEUED_URLS", "100000"))),
            user_agent=os.getenv(
                "EASYSEARCH_USER_AGENT",
                "EasySearchBot/0.1 (+https://example.org/easysearch-bot; "
                "contact: replace-this-with-your-contact)",
            ),
            seed_urls=_csv_env("EASYSEARCH_SEEDS"),
            allowed_domains=_csv_env("EASYSEARCH_ALLOWED_DOMAINS"),
        )


@dataclass(frozen=True, slots=True)
class RankingConfig:
    """Configurable weights for the classical ranking pipeline."""
    bm25_weight: float = 1.0
    pagerank_weight: float = 0.15
    title_match_weight: float = 0.25
    freshness_weight: float = 0.05
    domain_trust_weight: float = 0.05
    max_results_per_domain: int = 3
    pagerank_damping: float = 0.85


@dataclass(frozen=True, slots=True)
class EasySearchConfig:
    """Top-level application configuration."""
    database_path: Path = PROJECT_ROOT / "data" / "easysearch.sqlite3"
    crawler: CrawlerConfig = field(default_factory=CrawlerConfig.from_env)
    ranking: RankingConfig = field(default_factory=RankingConfig)

    @classmethod
    def from_env(cls) -> "EasySearchConfig":
        """Create application configuration, honoring EASYSEARCH_DB_PATH."""
        configured_path = os.getenv("EASYSEARCH_DB_PATH")
        return cls(
            database_path=Path(configured_path).expanduser() if configured_path else PROJECT_ROOT / "data" / "easysearch.sqlite3",
            crawler=CrawlerConfig.from_env(),
        )


config = EasySearchConfig.from_env()
