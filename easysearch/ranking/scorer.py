"""Calibrated classical ranking and host-level diversity."""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import median
from urllib.parse import unquote, urlsplit

from easysearch.query.normalize import normalize_text, query_variants, tokenize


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
    content_type: str = "text/html"


@dataclass(frozen=True, slots=True)
class ScoredCandidate:
    candidate: Candidate
    score: float


def _field_coverage(query: str, value: str) -> float:
    """Best query-term coverage across normalized script/morphology variants."""
    field_terms = set(tokenize(value))
    variants = [set(tokenize(variant)) for variant in query_variants(query)]
    variants = [terms for terms in variants if terms]
    if not field_terms or not variants:
        return 0.0
    return max(len(terms & field_terms) / len(terms) for terms in variants)


def title_match_score(query: str, title: str) -> float:
    """Fraction of distinct query terms present in the title."""
    return _field_coverage(query, title)


def description_match_score(query: str, description: str) -> float:
    """Query coverage in the page description."""
    return _field_coverage(query, description)


def url_match_score(query: str, url: str) -> float:
    """Query coverage in the decoded URL path and hostname."""
    parsed = urlsplit(url)
    searchable_url = unquote(f"{parsed.hostname or ''} {parsed.path}").replace("-", " ").replace("_", " ")
    return _field_coverage(query, searchable_url)


def exact_phrase_score(query: str, candidate: Candidate) -> float:
    """Small deterministic boost for a literal query phrase in title/description."""
    phrases = [normalize_text(value) for value in query_variants(query)]
    fields = (normalize_text(candidate.title), normalize_text(candidate.description))
    if not any(phrase and phrase in field for phrase in phrases for field in fields):
        return 0.0
    return 1.0


def _bm25_relevance(ranks: list[float]) -> list[float]:
    """Map SQLite's lower-is-better BM25 values to smooth [0, 1] relevance.

    A median distance scale avoids min/max normalization where one outlier can
    flatten nearly every other candidate to zero.
    """
    if not ranks:
        return []
    best = min(ranks)
    distances = [max(0.0, value - best) for value in ranks]
    positive = [value for value in distances if value > 0]
    scale = median(positive) if positive else 1.0
    scale = max(scale, 1e-12)
    return [math.exp(-distance / scale) for distance in distances]


def score_candidates(query: str, candidates: list[Candidate], *,
                     bm25_weight: float = 1.0,
                     pagerank_weight: float = 0.15,
                     title_weight: float = 0.25,
                     description_weight: float = 0.10,
                     url_weight: float = 0.05,
                     exact_phrase_weight: float = 0.10) -> list[ScoredCandidate]:
    """Blend BM25, PageRank, and query matches in important page fields."""
    if not candidates:
        return []
    bm25_scores = _bm25_relevance([item.bm25_rank for item in candidates])
    # Log compression prevents a few high-PageRank hubs dominating relevance.
    pr_values = [math.log1p(max(0.0, item.pagerank)) for item in candidates]
    max_pr = max(pr_values, default=0.0)
    pr_scores = [value / max_pr if max_pr else 0.0 for value in pr_values]
    weights = [max(0.0, value) for value in (
        bm25_weight, pagerank_weight, title_weight, description_weight,
        url_weight, exact_phrase_weight,
    )]
    weight_total = sum(weights)
    if weight_total == 0:
        weights = [1.0, 0.0, 0.0, 0.0, 0.0, 0.0]
        weight_total = 1.0

    scored: list[ScoredCandidate] = []
    for item, bm25_score, pagerank_score in zip(candidates, bm25_scores, pr_scores):
        signals = (
            bm25_score,
            pagerank_score,
            title_match_score(query, item.title),
            description_match_score(query, item.description),
            url_match_score(query, item.url),
            exact_phrase_score(query, item),
        )
        score = sum(weight * signal for weight, signal in zip(weights, signals)) / weight_total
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
