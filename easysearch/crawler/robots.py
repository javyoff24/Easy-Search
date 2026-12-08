"""Cached robots.txt policy handling (RFC 9309-compatible parser)."""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from easysearch.config import CrawlerConfig
from easysearch.db.database import get_connection

logger = logging.getLogger(__name__)
ROBOTS_TTL_SECONDS = 24 * 60 * 60
ROBOTS_MAX_BYTES = 512_000


@dataclass(frozen=True, slots=True)
class RobotsPolicy:
    parser: RobotFileParser
    crawl_delay: float | None
    available: bool = True
    sitemaps: tuple[str, ...] = ()

    def allows(self, url: str, user_agent: str) -> bool:
        return self.available and self.parser.can_fetch(user_agent, url)


class RobotsManager:
    def __init__(self, config: CrawlerConfig, database_path=None):
        self.config = config
        self.database_path = database_path
        self._cache: dict[str, RobotsPolicy] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def policy(self, client: httpx.AsyncClient, origin_url: str) -> RobotsPolicy:
        parts = urlsplit(origin_url)
        origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
        lock = self._locks.setdefault(origin, asyncio.Lock())
        async with lock:
            if origin in self._cache:
                return self._cache[origin]
            return await self._load_policy(client, origin_url)

    async def _load_policy(self, client: httpx.AsyncClient, origin_url: str) -> RobotsPolicy:
        parts = urlsplit(origin_url)
        origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
        host = parts.hostname or ""
        if origin in self._cache:
            return self._cache[origin]

        connection = get_connection(self.database_path)
        try:
            row = connection.execute(
                "SELECT robots_txt, robots_checked_at, crawl_delay, is_allowed "
                "FROM domains WHERE domain = ?", (origin,)
            ).fetchone()
            if row and row["robots_checked_at"] and row["robots_txt"] is not None:
                try:
                    checked = datetime.fromisoformat(row["robots_checked_at"]).replace(
                        tzinfo=timezone.utc
                    ).timestamp()
                    if time.time() - checked < ROBOTS_TTL_SECONDS:
                        policy = self._parse(row["robots_txt"], row["crawl_delay"])
                        if not row["is_allowed"]:
                            policy = RobotsPolicy(policy.parser, policy.crawl_delay, False, policy.sitemaps)
                        self._cache[origin] = policy
                        return policy
                except (TypeError, ValueError):
                    pass
        finally:
            connection.close()

        robots_url = origin + "/robots.txt"
        try:
            async with client.stream("GET", robots_url, headers={"Accept": "text/plain"}) as response:
                status = response.status_code
                if status in (401, 403) or status >= 500 or status in (408, 429):
                    text, allowed = "User-agent: *\nDisallow: /", 0
                elif status == 404:
                    text, allowed = "", 1
                elif status < 400:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > ROBOTS_MAX_BYTES:
                            break
                    text = bytes(body[:ROBOTS_MAX_BYTES]).decode("utf-8", errors="replace")
                    allowed = 1
                else:
                    text, allowed = "User-agent: *\nDisallow: /", 0
        except (httpx.HTTPError, UnicodeError) as exc:
            logger.warning("Could not retrieve %s: %s; failing closed", robots_url, exc)
            text, allowed = "User-agent: *\nDisallow: /", 0

        policy = self._parse(text, None)
        connection = get_connection(self.database_path)
        try:
            connection.execute(
                """INSERT INTO domains(domain, robots_txt, robots_checked_at, crawl_delay, is_allowed, updated_at)
                   VALUES(?, ?, CURRENT_TIMESTAMP, ?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(domain) DO UPDATE SET robots_txt=excluded.robots_txt,
                   robots_checked_at=CURRENT_TIMESTAMP, crawl_delay=excluded.crawl_delay,
                   is_allowed=excluded.is_allowed, updated_at=CURRENT_TIMESTAMP""",
                (origin, text, policy.crawl_delay, allowed),
            )
            connection.commit()
        finally:
            connection.close()
        if not allowed:
            policy = RobotsPolicy(policy.parser, policy.crawl_delay, False)
        self._cache[origin] = policy
        return policy

    def _parse(self, text: str, cached_delay: float | None) -> RobotsPolicy:
        parser = RobotFileParser()
        parser.parse(text.splitlines())
        delay = (
            parser.crawl_delay(self.config.user_agent)
            or parser.crawl_delay("*")
            or cached_delay
        )
        sitemaps = tuple(
            line.split(":", 1)[1].strip()
            for line in text.splitlines()
            if line.strip().lower().startswith("sitemap:") and line.split(":", 1)[1].strip()
        )
        return RobotsPolicy(parser, float(delay) if delay is not None else None, True, sitemaps)
