import pytest

from irc.rag import metrics as m
from irc.rag.fusion import dedupe_keep_order, reciprocal_rank_fusion


def test_hit_at_k() -> None:
    assert m.hit_at_k("b", ["a", "b", "c"], 1) == 0.0
    assert m.hit_at_k("b", ["a", "b", "c"], 2) == 1.0
    assert m.mean_hit_at_k(["a", "z"], [["a"], ["x", "y"]], 3) == 0.5


def test_rrf_rewards_agreement() -> None:
    # "b" is 2nd in both lists, "a" and "c" are 1st in one and absent in the other
    fused = reciprocal_rank_fusion([["a", "b"], ["c", "b"]])
    assert fused[0] == "b"
    assert set(fused) == {"a", "b", "c"}


def test_rrf_single_list_keeps_order() -> None:
    assert reciprocal_rank_fusion([["x", "y", "z"]]) == ["x", "y", "z"]


def test_dedupe_keeps_best_position() -> None:
    assert dedupe_keep_order(["a", "b", "a", "c", "b"]) == ["a", "b", "c"]


# ---- mrr: your Phase 2 exercise. Goes live once implemented. ----


def _mrr(expected, rankings) -> float:
    try:
        return m.mrr(expected, rankings)
    except NotImplementedError:
        pytest.skip("TODO(you): implement irc.rag.metrics.mrr")


def test_mrr_docstring_example() -> None:
    assert _mrr(["a", "b", "c"], [["a", "x"], ["x", "b"], ["x", "y"]]) == pytest.approx(0.5)


def test_mrr_perfect() -> None:
    assert _mrr(["a", "b"], [["a"], ["b", "a"]]) == 1.0


def test_mrr_third_place() -> None:
    assert _mrr(["c"], [["a", "b", "c"]]) == pytest.approx(1 / 3)
