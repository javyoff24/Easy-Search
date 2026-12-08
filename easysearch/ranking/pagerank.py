"""Pure-Python PageRank over the crawled internal-link graph.

The implementation deliberately avoids NetworkX's optional SciPy/NumPy
backend so the search engine can run on a minimal free hosting instance.
"""
from __future__ import annotations

import argparse
import logging
from dataclasses import dataclass

from easysearch.db.database import get_connection, initialize_database

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PageRankStats:
    nodes: int
    edges: int
    updated: int


def _pagerank(
    page_ids: list[int],
    edges: list[tuple[int, int]],
    damping: float,
    max_iterations: int,
    tolerance: float,
) -> dict[int, float]:
    """Calculate normalized PageRank using only Python dictionaries and lists."""
    count = len(page_ids)
    if not count:
        return {}

    valid = set(page_ids)
    outgoing: dict[int, set[int]] = {page_id: set() for page_id in page_ids}
    for source, target in edges:
        if source in valid and target in valid and source != target:
            outgoing[source].add(target)

    scores = {page_id: 1.0 / count for page_id in page_ids}
    base = (1.0 - damping) / count

    for _ in range(max_iterations):
        dangling_mass = sum(
            scores[page_id] for page_id, targets in outgoing.items() if not targets
        )
        updated = {
            page_id: base + damping * dangling_mass / count
            for page_id in page_ids
        }

        for source, targets in outgoing.items():
            if not targets:
                continue
            contribution = damping * scores[source] / len(targets)
            for target in targets:
                updated[target] += contribution

        difference = sum(abs(updated[page_id] - scores[page_id]) for page_id in page_ids)
        scores = updated
        if difference < tolerance:
            break

    return scores


def calculate_pagerank(
    database_path=None,
    damping: float = 0.85,
    max_iterations: int = 100,
    tolerance: float = 1e-8,
) -> PageRankStats:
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
        link_rows = connection.execute(
            """SELECT DISTINCT source_page_id, target_page_id
               FROM links
               WHERE target_page_id IS NOT NULL"""
        ).fetchall()
        edges = [
            (int(row["source_page_id"]), int(row["target_page_id"]))
            for row in link_rows
        ]

        scores = _pagerank(page_ids, edges, damping, max_iterations, tolerance)
        connection.execute("UPDATE pages SET pagerank=0.0")
        connection.executemany(
            "UPDATE pages SET pagerank=? WHERE page_id=?",
            [(float(score), page_id) for page_id, score in scores.items()],
        )
        connection.commit()
        edge_count = sum(
            1 for source, target in edges
            if source in scores and target in scores and source != target
        )
        return PageRankStats(len(page_ids), edge_count, len(scores))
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
    print(
        f"PageRank complete: {stats.nodes} pages, "
        f"{stats.edges} links, {stats.updated} scores"
    )


if __name__ == "__main__":
    main()
