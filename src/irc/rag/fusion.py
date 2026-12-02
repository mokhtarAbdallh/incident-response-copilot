"""Combining ranked lists.

Reciprocal Rank Fusion (Cormack et al., 2009): each list votes for its items with
1 / (k + rank). Items ranked high in either list (or decently in both) end up on top.

Why ranks and not scores: BM25 scores are unbounded (0..30+), cosine similarity is in
[-1, 1]. Adding them directly would let BM25 dominate. Ranks are on the same scale.
k = 60 is the value from the paper; it damps the advantage of rank 1 over rank 2.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Hashable, Sequence


def reciprocal_rank_fusion[T: Hashable](rankings: Sequence[Sequence[T]], k: int = 60) -> list[T]:
    scores: dict[T, float] = defaultdict(float)
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] += 1.0 / (k + rank)
    # ties: keep first-seen order (sorted is stable, dict keeps insertion order)
    return sorted(scores, key=lambda item: scores[item], reverse=True)


def dedupe_keep_order[T: Hashable](items: Sequence[T]) -> list[T]:
    """Chunk-level ranking -> runbook-level ranking: keep each runbook's best position."""
    seen: set[T] = set()
    return [x for x in items if not (x in seen or seen.add(x))]
