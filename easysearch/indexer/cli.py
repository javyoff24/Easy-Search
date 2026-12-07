"""CLI for parsing and indexing crawled pages."""
import argparse
import logging
from easysearch.indexer.pipeline import PageIndexer

def main() -> None:
    parser = argparse.ArgumentParser(description="Parse and index crawled EasySearch pages")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--rebuild", action="store_true", help="Rebuild parsed fields and FTS index")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    indexer = PageIndexer()
    stats = indexer.reindex_all(args.batch_size) if args.rebuild else indexer.index_pending(args.batch_size)
    print(f"Processed: {stats.processed}; indexed: {stats.indexed}; duplicates: {stats.duplicates}; empty: {stats.empty}; failed: {stats.failed}")

if __name__ == "__main__":
    main()
