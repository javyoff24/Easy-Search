"""PageRank calculation over the crawled internal-link graph."""
from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass

import networkx as nx

from easysearch.db.database import get_connection, initialize_database

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PageRankStats:
    nodes: int
    edges: int
    updated: int


def calculate_pagerank(database_path=None, damping: float = 0.85,
                       max_iterations: int = 100, tolerance: float = 1e-8) -> PageRankStats:
    """Calculate PageRank for indexed canonical pages and persist scores."""
    if not 0.0 < damping < 1.0:
        raise ValueError("damping must be between 0 and 1")
    if max_iterations < 1 or tolerance <= 0:
        raise ValueError("max_iterations and tolerance must be positive")

    initialize_database(database_path)
    connection = get_connection(database_path)
    try:
        page_rows = connection.execute(
            """SELECT page_id FROM pages
               WHERE indexed_at IS NOT NULL AND duplicate_of_page_id IS NULL"""
        ).fetchall()
        page_ids = [int(row["page_id"]) for row in page_rows]
        graph = nx.DiGraph()
        graph.add_nodes_from(page_ids)

        link_rows = connection.execute(
            """SELECT DISTINCT source_page_id, target_page_id
               FROM links
               WHERE target_page_id IS NOT NULL"""
        ).fetchall()
        valid_ids = set(page_ids)
        edges = [
            (int(row["source_page_id"]), int(row["target_page_id"]))
            for row in link_rows
            if int(row["source_page_id"]) in valid_ids
            and int(row["target_page_id"]) in valid_ids
            and int(row["source_page_id"]) != int(row["target_page_id"])
        ]
        graph.add_edges_from(edges)

        scores = nx.pagerank(
            graph, alpha=damping, max_iter=max_iterations, tol=tolerance
        ) if page_ids else {}
        connection.execute("UPDATE pages SET pagerank=0.0")
        connection.executemany(
            "UPDATE pages SET pagerank=? WHERE page_id=?",
            [(float(score), page_id) for page_id, score in scores.items()],
        )
        connection.commit()
        return PageRankStats(len(page_ids), graph.number_of_edges(), len(scores))
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Calculate EasySearch PageRank")
    parser.add_argument("--damping", type=float, default=0.85)
    parser.add_argument("--max-iterations", type=int, default=100)
    args = parser.parse_args()
    stats = calculate_pagerank(damping=args.damping, max_iterations=args.max_iterations)
    print(f"PageRank complete: {stats.nodes} pages, {stats.edges} links, {stats.updated} scores")


if __name__ == "__main__":
    main()
