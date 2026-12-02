"""Turn per-minute anomaly flags into incidents ("runs" of consecutive flagged minutes).

An on-call engineer does not want 14 separate "minute 10:03 is anomalous" lines. They want
"one incident from 10:01 to 10:14, peak score 0.71". This module does that grouping.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Run:
    start: int  # index of first flagged minute (inclusive)
    end: int  # index of last flagged minute (inclusive)
    peak: int  # index of the highest score inside the run


def flagged_runs(flags: list[bool], scores: list[float], max_gap: int = 2) -> list[Run]:
    """Group flagged positions into runs.

    Two flagged minutes belong to the same run if at most `max_gap` unflagged minutes
    separate them (a spike that dips under the threshold for one minute is still one
    incident). Runs are returned in time order.

    Examples (F = flagged, . = not):
        "FF.FF"  with max_gap=1 -> one run  0..4
        "FF..FF" with max_gap=1 -> two runs 0..1 and 4..5
        "....."                 -> []

    Raise ValueError if `flags` and `scores` have different lengths.

    TODO(you, Phase 3): implement this (~10 lines). Tests: tests/ml/test_runs.py
    Hints: walk the list once; remember where the current run started, the last flagged
    index, and the best score so far. Close the run when the gap gets too big.
    """
    raise NotImplementedError("Phase 3 TODO: implement flagged_runs")
