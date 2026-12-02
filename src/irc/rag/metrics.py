"""Retrieval metrics. Each query has ONE expected runbook id and a ranked list of
retrieved runbook ids (best first, no duplicates)."""

from __future__ import annotations

from collections.abc import Sequence


def hit_at_k(expected: str, ranked: Sequence[str], k: int) -> float:
    """1.0 if the expected runbook is in the top k results, else 0.0."""
    return 1.0 if expected in ranked[:k] else 0.0


def mean_hit_at_k(expected: Sequence[str], rankings: Sequence[Sequence[str]], k: int) -> float:
    return sum(hit_at_k(e, r, k) for e, r in zip(expected, rankings, strict=True)) / len(expected)


def mrr(expected: Sequence[str], rankings: Sequence[Sequence[str]]) -> float:
    """Mean Reciprocal Rank over all queries.

    For each query: find the 1-based rank of the expected id in its ranking.
    Reciprocal rank = 1 / rank, or 0.0 if the expected id is not in the ranking at all.
    MRR = the average of those numbers over all queries.

    Example:
        expected = ["a", "b", "c"]
        rankings = [["a", "x"],  # rank 1 -> 1.0
                    ["x", "b"],  # rank 2 -> 0.5
                    ["x", "y"]]  # missing -> 0.0
        mrr = (1.0 + 0.5 + 0.0) / 3 = 0.5

    Why it matters vs hit@k: hit@3 treats "found at 1" and "found at 3" the same. MRR rewards
    putting the right runbook FIRST, which is what an agent reading only the top result needs.

    TODO(you): implement (about 4 lines). Then run:
        uv run pytest tests/rag/test_metrics.py
    """
    raise NotImplementedError("TODO(you): Phase 2 exercise, see docstring")
