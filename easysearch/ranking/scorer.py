"""Classical result scoring and host-level diversity."""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

from easysearch.query.normalize import query_variants, tokenize


@dataclass(frozen=True, slots=True)
class Candidate:
    page_id: int
    url: str
    title: str
    description: str
    snippet: str
    language: str
    published_at: str | None
    bm25_rank: float
    pagerank: float


@dataclass(frozen=True, slots=True)
class ScoredCandidate:
    candidate: Candidate
    score: float


def title_match_score(query: str, title: str) -> float:
    """Fraction of distinct query terms present in the title."""
    title_terms = set(tokenize(title))
    variants = [set(tokenize(variant)) for variant in query_variants(query)]
    variants = [terms for terms in variants if terms]
    if not variants:
        return 0.0
    # Script variants are alternatives, not extra required query terms.
    return max(len(terms & title_terms) / len(terms) for terms in variants)


def score_candidates(query: str, candidates: list[Candidate], *,
                     bm25_weight: float = 1.0,
                     pagerank_weight: float = 0.15,
                     title_weight: float = 0.25) -> list[ScoredCandidate]:
    """Combine normalized BM25 relevance, PageRank, and title coverage."""
    if not candidates:
        return []
    ranks = [item.bm25_rank for item in candidates]
    best, worst = min(ranks), max(ranks)
    rank_span = worst - best
    max_pr = max((max(0.0, item.pagerank) for item in candidates), default=0.0)
    weight_total = max(0.0, bm25_weight) + max(0.0, pagerank_weight) + max(0.0, title_weight)
    if weight_total == 0:
        weight_total = 1.0
        bm25_weight, pagerank_weight, title_weight = 1.0, 0.0, 0.0

    scored: list[ScoredCandidate] = []
    for item in candidates:
        bm25_score = 1.0 if rank_span == 0 else (worst - item.bm25_rank) / rank_span
        pagerank_score = max(0.0, item.pagerank) / max_pr if max_pr else 0.0
        title_score = title_match_score(query, item.title)
        score = (
            max(0.0, bm25_weight) * bm25_score
            + max(0.0, pagerank_weight) * pagerank_score
            + max(0.0, title_weight) * title_score
        ) / weight_total
        scored.append(ScoredCandidate(item, score))
    return sorted(scored, key=lambda row: (-row.score, row.candidate.page_id))


def diversify_by_domain(results: list[ScoredCandidate],
                        max_per_domain: int = 3) -> list[ScoredCandidate]:
    """Keep the strongest results while limiting repeated hosts."""
    if max_per_domain < 1:
        return results
    counts: dict[str, int] = {}
    output: list[ScoredCandidate] = []
    for result in results:
        host = (urlsplit(result.candidate.url).hostname or "").casefold()
        counts.setdefault(host, 0)
        if counts[host] >= max_per_domain:
            continue
        counts[host] += 1
        output.append(result)
    return output
