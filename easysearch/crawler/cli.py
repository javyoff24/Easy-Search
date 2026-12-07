"""Command-line entry point for EasySearch crawling."""
from __future__ import annotations

import argparse
import asyncio
import logging
import signal

from easysearch.config import config
from easysearch.crawler.engine import AsyncCrawler


async def _run(args) -> None:
    crawler = AsyncCrawler()
    seeds = tuple(args.seed or config.crawler.seed_urls)
    if not seeds:
        raise SystemExit("No seed URLs. Pass --seed https://example.com or set EASYSEARCH_SEEDS.")
    added = await crawler.seed(seeds)
    logging.info("Added %d seed URL(s) to the frontier", added)
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(crawler.stop()))
        except (NotImplementedError, RuntimeError):
            pass
    stats = await crawler.crawl()
    logging.info("Crawl finished: %s", stats)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the EasySearch asynchronous crawler")
    parser.add_argument("--seed", action="append", help="Seed URL (repeatable)")
    parser.add_argument("--log-level", default="INFO",
                        choices=("DEBUG", "INFO", "WARNING", "ERROR"))
    args = parser.parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
