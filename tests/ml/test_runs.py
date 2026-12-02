import pytest

from irc.ml.runs import Run, flagged_runs


def _flags(pattern: str) -> list[bool]:
    return [c == "F" for c in pattern]


@pytest.fixture(autouse=True)
def _skip_until_implemented():
    try:
        flagged_runs([], [])
    except NotImplementedError:
        pytest.skip("flagged_runs is your Phase 3 TODO")


def test_no_flags_no_runs() -> None:
    assert flagged_runs(_flags("....."), [0.0] * 5) == []


def test_small_gap_is_bridged() -> None:
    assert flagged_runs(_flags("FF.FF"), [0.1, 0.2, 0.0, 0.9, 0.3], max_gap=1) == [Run(0, 4, 3)]


def test_big_gap_splits() -> None:
    runs = flagged_runs(_flags("FF..FF"), [0.5, 0.1, 0, 0, 0.2, 0.8], max_gap=1)
    assert runs == [Run(0, 1, 0), Run(4, 5, 5)]


def test_run_at_the_end_is_closed() -> None:
    assert flagged_runs(_flags("...F"), [0, 0, 0, 1.0]) == [Run(3, 3, 3)]


def test_max_gap_zero_means_strictly_consecutive() -> None:
    assert len(flagged_runs(_flags("F.F"), [1, 0, 1], max_gap=0)) == 2


def test_lengths_must_match() -> None:
    with pytest.raises(ValueError):
        flagged_runs(_flags("FF"), [1.0])
