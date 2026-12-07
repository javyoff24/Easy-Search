"""Cached robots.txt policy handling (RFC 9309-compatible parser)."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from easysearch.config import CrawlerConfig
from easysearch.db.database import get_connection

logger = logging.getLogger(__name__)
ROBOTS_TTL_SECONDS = 24 * 60 * 60


@dataclass(frozen=True, slots=True)
class RobotsPolicy:
    parser: RobotFileParser
    crawl_delay: float | None
    available: bool = True

    def allows(self, url: str, user_agent: str) -> bool:
        return self.available and self.parser.can_fetch(user_agent, url)


class RobotsManager:
    def __init__(self, config: CrawlerConfig, database_path=None):
        self.config = config
        self.database_path = database_path
        self._cache: dict[str, RobotsPolicy] = {}

    async def policy(self, client: httpx.AsyncClient, origin_url: str) -> RobotsPolicy:
        parts = urlsplit(origin_url)
        origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
        host = parts.hostname or ""
        cached = self._cache.get(origin)
        if cached:
            return cached

        now = time.time()
        connection = get_connection(self.database_path)
        try:
            row = connection.execute(
                "SELECT robots_txt, robots_checked_at, crawl_delay, is_allowed "
                "FROM domains WHERE domain = ?", (host,)
            ).fetchone()
            fresh = False
            if row and row["robots_checked_at"]:
                try:
                    checked = datetime.fromisoformat(row["robots_checked_at"]).replace(tzinfo=timezone.utc).timestamp()
                    fresh = now - checked < ROBOTS_TTL_SECONDS
                except ValueError:
                    fresh = False
            if fresh and row["robots_txt"] is not None:
                result = self._parse(row["robots_txt"], row["crawl_delay"])
                if not row["is_allowed"]:
                    result = RobotsPolicy(result.parser, result.crawl_delay, False)
                self._cache[origin] = result
                return result
        finally:
            connection.close()

        robots_url = origin + "/robots.txt"
        try:
            async with client.stream("GET", robots_url, headers={"Accept": "text/plain"}) as response:
                status_code = response.status_code
                if status_code in (401, 403):
                    text, allowed = "User-agent: *\\nDisallow: /", 0
                elif status_code == 404:
                    text, allowed = "", 1
                elif status_code < 400:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 512_000:
                            break
                    text, allowed = body[:512_000].decode("utf-8", errors="replace"), 1
                else:
                    text, allowed = "User-agent: *\\nDisallow: /", 0
            if False:
                text = "User-agent: *\nDisallow: /"
                allowed = 0
            elif response.status_code == 404:
                text, allowed = "", 1
            elif response.status_code < 400:
                text, allowed = response.text[:512_000], 1
            else:
                # Fail closed for server errors and unexpected responses.
                text, allowed = "User-agent: *\\nDisallow: /", 0
        except (httpx.HTTPError, UnicodeError) as exc:
            logger.warning("Could not retrieve %s: %s; failing closed", robots_url, exc)
            text, allowed = "User-agent: *\\nDisallow: /", 0

        result = self._parse(text, None)
        connection = get_connection(self.database_path)
        try:
            connection.execute(
                """INSERT INTO domains(domain, robots_txt, robots_checked_at, crawl_delay, is_allowed, updated_at)
                   VALUES(?, ?, CURRENT_TIMESTAMP, ?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(domain) DO UPDATE SET robots_txt=excluded.robots_txt,
                   robots_checked_at=CURRENT_TIMESTAMP, crawl_delay=excluded.crawl_delay,
                   is_allowed=excluded.is_allowed, updated_at=CURRENT_TIMESTAMP""",
                (host, text, result.crawl_delay, allowed),
            )
            connection.commit()
        finally:
            connection.close()
        if not allowed:
            result = RobotsPolicy(result.parser, result.crawl_delay, False)
        self._cache[origin] = result
        return result

    def _parse(self, text: str, cached_delay: float | None) -> RobotsPolicy:
        parser = RobotFileParser()
        parser.parse(text.splitlines())
        delay = parser.crawl_delay(self.config.user_agent) or parser.crawl_delay("*") or cached_delay
        return RobotsPolicy(parser, float(delay) if delay is not None else None)
