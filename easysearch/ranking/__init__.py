"""Classical ranking components.

Keep scorer exports lazy: the query scorer imports query normalization, so
eagerly importing it here creates a package initialization cycle.
"""
from __future__ import annotations

from importlib import import_module

_EXPORTS = {
    "Candidate": (".scorer", "Candidate"),
    "ScoredCandidate": (".scorer", "ScoredCandidate"),
    "diversify_by_domain": (".scorer", "diversify_by_domain"),
    "score_candidates": (".scorer", "score_candidates"),
    "title_match_score": (".scorer", "title_match_score"),
    "PageRankStats": (".pagerank", "PageRankStats"),
    "calculate_pagerank": (".pagerank", "calculate_pagerank"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute = target
    value = getattr(import_module(module_name, __name__), attribute)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
