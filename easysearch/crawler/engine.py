"""Polite asynchronous HTML crawler with bounded queue growth."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from selectolax.parser import HTMLParser

from easysearch.config import CrawlerConfig, config as app_config
from easysearch.crawler.frontier import Frontier
from easysearch.crawler.robots import RobotsManager
from easysearch.crawler.url import host_resolves_publicly, is_allowed_domain, normalize_url, registrable_domain
from easysearch.db.database import get_connection, initialize_database
from easysearch.parser.document import SUPPORTED_CONTENT_TYPES

logger = logging.getLogger(__name__)
_REDIRECTS = {301, 302, 303, 307, 308}
_RETRYABLE = {408, 425, 429, 500, 502, 503, 504}


@dataclass(slots=True)
class FetchResult:
    status_code: int
    headers: httpx.Headers
    content: bytes
    encoding: str | None


class AsyncCrawler:
    def __init__(self, crawler_config: CrawlerConfig | None = None, database_path=None):
        self.config = crawler_config or app_config.crawler
        self.database_path = database_path
        self.frontier = Frontier(database_path)
        self.robots = RobotsManager(self.config, database_path)
        self._domain_locks: dict[str, asyncio.Lock] = {}
        self._domain_next: dict[str, float] = {}
        self._stop = asyncio.Event()
        self._client: httpx.AsyncClient | None = None
        self.stats = {"fetched": 0, "failed": 0, "skipped": 0, "discovered": 0,
                      "not_enqueued": 0}
        self.elapsed_seconds = 0.0
        self._sitemap_origins: set[str] = set()

    async def seed(self, urls: tuple[str, ...] | list[str]) -> int:
        initialize_database(self.database_path)
        added = 0
        for raw in urls:
            url = normalize_url(raw)
            if not url:
                logger.warning("Ignoring invalid or unsafe seed URL: %s", raw)
                continue
            host = urlsplit(url).hostname or ""
            if not is_allowed_domain(host, self.config.allowed_domains):
                logger.warning("Seed outside allowed domains: %s", url)
                continue
            added += self.frontier.enqueue(url, 0, max_queued=self.config.max_queued_urls)
        return added

    async def crawl(self) -> dict[str, int | float]:
        initialize_database(self.database_path)
        started = time.monotonic()
        recovered = self.frontier.recover_interrupted()
        if recovered:
            logger.info("Recovered %d interrupted queue item(s)", recovered)
        timeout = httpx.Timeout(self.config.request_timeout_seconds,
                                connect=self.config.connect_timeout_seconds)
        limits = httpx.Limits(max_connections=self.config.workers * 2,
                              max_keepalive_connections=self.config.workers)
        headers = dict(self.config.request_headers)
        headers["User-Agent"] = self.config.user_agent
        async with httpx.AsyncClient(timeout=timeout, limits=limits, headers=headers,
                                     follow_redirects=False, trust_env=False) as client:
            self._client = client
            workers = [asyncio.create_task(self._worker(i)) for i in range(self.config.workers)]
            try:
                await asyncio.gather(*workers)
            except asyncio.CancelledError:
                self._stop.set()
                for task in workers:
                    task.cancel()
                await asyncio.gather(*workers, return_exceptions=True)
                raise
            finally:
                self._client = None
        self.elapsed_seconds = max(0.000001, time.monotonic() - started)
        self.stats["queue_remaining"] = self.frontier.queued_count()
        self.stats["elapsed_seconds"] = round(self.elapsed_seconds, 3)
        self.stats["pages_per_second"] = round(self.stats["fetched"] / self.elapsed_seconds, 2)
        return dict(self.stats)

    async def stop(self) -> None:
        self._stop.set()

    async def _worker(self, worker_id: int) -> None:
        while not self._stop.is_set():
            item = self.frontier.claim(self.config.max_depth, self.config.max_pages)
            if item is None:
                if self.frontier.queued_count() == 0:
                    return
                await asyncio.sleep(0.25)
                continue
            try:
                outcome = await self._process(item["url"], item["depth"])
                if outcome == "done":
                    self.frontier.finish(item["queue_id"], "done")
                    self.stats["fetched"] += 1
                elif outcome == "skipped":
                    self.frontier.finish(item["queue_id"], "skipped")
                    self.stats["skipped"] += 1
                else:
                    self.frontier.finish(item["queue_id"], "failed", outcome)
                    self.stats["failed"] += 1
            except asyncio.CancelledError:
                self.frontier.finish(item["queue_id"], "queued", "Worker cancelled")
                raise
            except Exception as exc:
                logger.exception("Worker %s failed on %s", worker_id, item["url"])
                self.frontier.finish(item["queue_id"], "failed", str(exc))
                self.stats["failed"] += 1

    async def _process(self, initial_url: str, depth: int) -> str:
        current = initial_url
        redirects_seen = {current}
        for _ in range(6):
            parts = urlsplit(current)
            host = parts.hostname or ""
            if not is_allowed_domain(host, self.config.allowed_domains):
                return "skipped"
            if not await asyncio.to_thread(host_resolves_publicly, host):
                return "Unsafe or unresolvable host"
            policy = await self.robots.policy(self._client, current)
            if not policy.allows(current, self.config.user_agent):
                return "skipped"
            await self._discover_sitemaps(current, policy)
            response = await self._polite_get(current, registrable_domain(host), policy.crawl_delay)
            if isinstance(response, str):
                return response
            if response.status_code in _REDIRECTS:
                target = normalize_url(response.headers.get("location", ""), current)
                if not target or target in redirects_seen:
                    return "Redirect loop or invalid redirect"
                redirects_seen.add(target)
                current = target
                continue
            if response.status_code in _RETRYABLE:
                return f"HTTP {response.status_code} after retries"
            if response.status_code >= 400:
                return f"HTTP {response.status_code}"
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type not in SUPPORTED_CONTENT_TYPES:
                return "skipped"
            if not response.content:
                return "skipped"
            page_id = self._store_page(current, depth, response.status_code, response.content, content_type, response.encoding)
            discovered = []
            if content_type in {"text/html", "application/xhtml+xml"}:
                html = response.content.decode(response.encoding or "utf-8", errors="replace")
                discovered = self._extract_links(current, html, depth)
            if discovered:
                self._store_links(page_id, discovered)
                queue_items = [(target, depth + 1, current) for target, _anchor in discovered]
                added = self.frontier.enqueue_many(queue_items, max_queued=self.config.max_queued_urls)
                self.stats["discovered"] += added
                self.stats["not_enqueued"] += len(queue_items) - added
            return "done"
        return "Too many redirects"


    async def _discover_sitemaps(self, page_url: str, policy) -> None:
        """Enqueue a bounded set of same-site URLs advertised by robots.txt."""
        if self.config.max_sitemaps_per_domain <= 0 or self.config.max_sitemap_urls <= 0:
            return
        parts = urlsplit(page_url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin in self._sitemap_origins:
            return
        self._sitemap_origins.add(origin)
        sitemap_urls = list(policy.sitemaps[:self.config.max_sitemaps_per_domain])
        if not sitemap_urls:
            sitemap_urls = [origin + "/sitemap.xml"]
        discovered: list[tuple[str, int, str | None]] = []
        visited_sitemaps: set[str] = set()
        remaining = self.config.max_sitemap_urls
        for sitemap_url in sitemap_urls:
            normalized = normalize_url(sitemap_url)
            if not normalized or normalized in visited_sitemaps:
                continue
            sitemap_host = urlsplit(normalized).hostname or ""
            if not is_allowed_domain(sitemap_host, self.config.allowed_domains):
                continue
            if not await asyncio.to_thread(host_resolves_publicly, sitemap_host):
                continue
            sitemap_policy = await self.robots.policy(self._client, normalized)
            if not sitemap_policy.allows(normalized, self.config.user_agent):
                continue
            visited_sitemaps.add(normalized)
            response = await self._polite_get(normalized, registrable_domain(sitemap_host), sitemap_policy.crawl_delay)
            if isinstance(response, str) or response.status_code >= 400 or not response.content:
                continue
            try:
                root = ET.fromstring(response.content)
            except ET.ParseError:
                logger.debug("Ignoring invalid sitemap XML: %s", normalized)
                continue
            root_name = root.tag.rsplit("}", 1)[-1].lower()
            locs = [
                (node.text or "").strip()
                for node in root.iter()
                if node.tag.rsplit("}", 1)[-1].lower() == "loc" and (node.text or "").strip()
            ]
            if root_name == "sitemapindex":
                for child in locs[:self.config.max_sitemaps_per_domain]:
                    child_url = normalize_url(child)
                    if not child_url or child_url in visited_sitemaps:
                        continue
                    child_host = urlsplit(child_url).hostname or ""
                    if not is_allowed_domain(child_host, self.config.allowed_domains):
                        continue
                    if not await asyncio.to_thread(host_resolves_publicly, child_host):
                        continue
                    child_policy = await self.robots.policy(self._client, child_url)
                    if not child_policy.allows(child_url, self.config.user_agent):
                        continue
                    visited_sitemaps.add(child_url)
                    child_response = await self._polite_get(child_url, registrable_domain(child_host), child_policy.crawl_delay)
                    if isinstance(child_response, str) or child_response.status_code >= 400:
                        continue
                    try:
                        child_root = ET.fromstring(child_response.content)
                    except ET.ParseError:
                        continue
                    child_locs = [
                        (node.text or "").strip()
                        for node in child_root.iter()
                        if node.tag.rsplit("}", 1)[-1].lower() == "loc" and (node.text or "").strip()
                    ]
                    for loc in child_locs:
                        target = normalize_url(loc)
                        if not target:
                            continue
                        target_host = urlsplit(target).hostname or ""
                        if is_allowed_domain(target_host, self.config.allowed_domains):
                            discovered.append((target, 1, normalized))
                            remaining -= 1
                            if remaining <= 0:
                                break
                    if remaining <= 0:
                        break
            elif root_name == "urlset":
                for loc in locs:
                    target = normalize_url(loc)
                    if not target:
                        continue
                    target_host = urlsplit(target).hostname or ""
                    if is_allowed_domain(target_host, self.config.allowed_domains):
                        discovered.append((target, 1, normalized))
                        remaining -= 1
                        if remaining <= 0:
                            break
            if remaining <= 0:
                break
        if discovered:
            added = self.frontier.enqueue_many(discovered, max_queued=self.config.max_queued_urls)
            self.stats["discovered"] += added
            self.stats["not_enqueued"] += len(discovered) - added

    async def _polite_get(self, url: str, domain: str, robots_delay: float | None):
        delay = max(self.config.per_domain_delay_seconds, robots_delay or 0.0)
        lock = self._domain_locks.setdefault(domain, asyncio.Lock())
        async with lock:
            for attempt in range(self.config.max_retries + 1):
                wait = self._domain_next.get(domain, 0.0) - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                self._domain_next[domain] = time.monotonic() + delay
                try:
                    async with self._client.stream("GET", url) as response:
                        status = response.status_code
                        headers = response.headers
                        if status in _RETRYABLE or status in _REDIRECTS or status >= 400:
                            result = FetchResult(status, headers, b"", response.encoding)
                        else:
                            length = headers.get("content-length")
                            if length and length.isdigit() and int(length) > self.config.max_page_bytes:
                                return "Response exceeded max_page_bytes"
                            chunks = bytearray()
                            async for chunk in response.aiter_bytes():
                                chunks.extend(chunk)
                                if len(chunks) > self.config.max_page_bytes:
                                    return "Response exceeded max_page_bytes"
                            result = FetchResult(status, headers, bytes(chunks), response.encoding)
                    if result.status_code not in _RETRYABLE or attempt >= self.config.max_retries:
                        return result
                    retry_after = result.headers.get("retry-after")
                    try:
                        pause = min(60.0, max(0.0, float(retry_after))) if retry_after else 0.0
                    except ValueError:
                        pause = 0.0
                    await asyncio.sleep(max(pause, self.config.retry_backoff_seconds * (2 ** attempt)))
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    if attempt >= self.config.max_retries:
                        return f"Network error: {exc}"
                    await asyncio.sleep(self.config.retry_backoff_seconds * (2 ** attempt))
            return "Request failed after retries"

    def _store_page(self, url: str, depth: int, status_code: int, content: bytes | str, content_type: str = "text/html", encoding: str | None = None) -> int:
        if isinstance(content, str):
            content = content.encode("utf-8")
        digest = hashlib.sha256(content).hexdigest()
        host = urlsplit(url).hostname or ""
        is_html = content_type in {"text/html", "application/xhtml+xml"}
        try:
            raw_html = content.decode(encoding or "utf-8", errors="replace") if is_html else ""
        except LookupError:
            raw_html = content.decode("utf-8", errors="replace") if is_html else ""
        connection = get_connection(self.database_path)
        try:
            connection.execute(
                """INSERT INTO pages(url, canonical_url, domain, content_hash, status_code, depth,
                   raw_html, raw_content, content_type, crawled_at, updated_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                   ON CONFLICT(url) DO UPDATE SET canonical_url=excluded.canonical_url,
                   content_hash=excluded.content_hash, status_code=excluded.status_code,
                   depth=excluded.depth, raw_html=excluded.raw_html,
                   raw_content=excluded.raw_content, content_type=excluded.content_type,
                   indexed_at=NULL, duplicate_of_page_id=NULL,
                   crawled_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP""",
                (url, url, host, digest, status_code, depth, raw_html, content, content_type),
            )
            connection.commit()
            row = connection.execute("SELECT page_id FROM pages WHERE url = ?", (url,)).fetchone()
            return int(row["page_id"])
        finally:
            connection.close()

    def _store_links(self, source_page_id: int, links: list[tuple[str, str]]) -> None:
        connection = get_connection(self.database_path)
        try:
            connection.executemany(
                """INSERT INTO links(source_page_id, target_url, anchor_text)
                   VALUES(?, ?, ?) ON CONFLICT(source_page_id, target_url)
                   DO UPDATE SET anchor_text=excluded.anchor_text""",
                [(source_page_id, target, anchor) for target, anchor in links],
            )
            connection.commit()
        finally:
            connection.close()

    def _extract_links(self, source_url: str, html: str, depth: int) -> list[tuple[str, str]]:
        if depth >= self.config.max_depth:
            return []
        tree = HTMLParser(html)
        results: list[tuple[str, str]] = []
        seen = set()
        for node in tree.css("a[href]"):
            target = normalize_url(node.attributes.get("href", ""), source_url)
            if not target or target in seen:
                continue
            seen.add(target)
            host = urlsplit(target).hostname or ""
            if not is_allowed_domain(host, self.config.allowed_domains):
                continue
            anchor = " ".join(node.text(strip=True).split())[:500]
            results.append((target, anchor))
            if len(results) >= self.config.max_links_per_page:
                break
        return results
