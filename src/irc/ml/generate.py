"""Synthetic service metrics with injected, labeled anomalies.

One row per minute. Four metrics share a "traffic" signal with daily seasonality (quiet at
02:00, peak at 14:00) and quieter weekends, plus Gaussian noise. Three anomaly types:

- spike:    3-15 min burst. Either CPU jumps, or latency + error rate jump together
            (what a 5xx incident looks like).
- drift:    memory leak. mem_pct ramps up linearly over 1-3 h, then drops (pod restarted).
- flatline: one metric frozen at a constant value for 30-120 min (stuck exporter).

Every anomalous row is labeled (is_anomaly=1, anomaly_type, anomaly_id), so we can compute
precision/recall. Same seed -> same data.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

METRICS = ["cpu_pct", "mem_pct", "latency_p95_ms", "error_rate"]
ANOMALY_TYPES = ("spike", "drift", "flatline")
MINUTES_PER_DAY = 1440

# Expected events per day, and (min, max) duration in minutes.
EVENT_RATES = {"spike": 2.0, "drift": 0.4, "flatline": 0.4}
EVENT_LENGTHS = {"spike": (3, 15), "drift": (60, 180), "flatline": (30, 120)}
MIN_GAP = 120  # minutes of normal data between events, so events don't overlap

START = pd.Timestamp("2026-01-05 00:00")  # a Monday


def _baseline(n: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    t = np.arange(n)
    minute_of_day = t % MINUTES_PER_DAY
    weekday = (START.day_of_week + t // MINUTES_PER_DAY) % 7
    # sin peaks a quarter period after its zero: (840 - 480) / 1440 = 0.25 -> peak at 14:00
    traffic = 0.5 + 0.5 * np.sin(2 * np.pi * (minute_of_day - 480) / MINUTES_PER_DAY)
    traffic = traffic * np.where(weekday >= 5, 0.7, 1.0)

    cpu = 25 + 45 * traffic + rng.normal(0, 3, n)
    mem = 50 + 8 * traffic + rng.normal(0, 1.0, n)
    latency = 100 + 80 * traffic + rng.normal(0, 8, n)
    errors = 0.004 + 0.004 * traffic + rng.normal(0, 0.0008, n)
    return {
        "cpu_pct": np.clip(cpu, 0, 100),
        "mem_pct": np.clip(mem, 0, 100),
        "latency_p95_ms": np.clip(latency, 1, None),
        "error_rate": np.clip(errors, 0, 1),
    }


def _place_events(n: int, days: int, rng: np.random.Generator) -> list[tuple[str, int, int]]:
    """Return non-overlapping (kind, start, length), sorted by start.

    The first day is kept clean: features compare against "same time yesterday",
    so day 1 is only warm-up.
    """
    wanted = [k for k, rate in EVENT_RATES.items() for _ in range(rng.poisson(rate * days))]
    rng.shuffle(wanted)
    taken = np.zeros(n, dtype=bool)
    events: list[tuple[str, int, int]] = []
    for kind in wanted:
        lo, hi = EVENT_LENGTHS[kind]
        length = int(rng.integers(lo, hi + 1))
        for _ in range(100):  # rejection sampling for a free slot
            start = int(rng.integers(MINUTES_PER_DAY + MIN_GAP, n - length - MIN_GAP))
            if not taken[start - MIN_GAP : start + length + MIN_GAP].any():
                taken[start : start + length] = True
                events.append((kind, start, length))
                break
    return sorted(events, key=lambda e: e[1])


def generate_metrics(days: int = 42, seed: int = 42) -> pd.DataFrame:
    """Columns: timestamp, the 4 METRICS, is_anomaly (0/1), anomaly_type ("" if normal),
    anomaly_id (-1 if normal), anomaly_metric ("" if normal: which metric was hit)."""
    rng = np.random.default_rng(seed)
    n = days * MINUTES_PER_DAY
    m = _baseline(n, rng)

    is_anomaly = np.zeros(n, dtype=np.int8)
    a_type = np.full(n, "", dtype=object)
    a_id = np.full(n, -1, dtype=np.int64)
    a_metric = np.full(n, "", dtype=object)

    for event_id, (kind, s, length) in enumerate(_place_events(n, days, rng)):
        w = slice(s, s + length)
        if kind == "spike":
            if rng.random() < 0.5:
                m["cpu_pct"][w] = np.clip(m["cpu_pct"][w] + rng.uniform(30, 50), 0, 100)
                hit = "cpu_pct"
            else:
                m["latency_p95_ms"][w] *= rng.uniform(2.0, 3.5)
                m["error_rate"][w] += rng.uniform(0.03, 0.08)
                hit = "latency_p95_ms"
        elif kind == "drift":
            m["mem_pct"][w] += np.linspace(0, rng.uniform(15, 30), length)
            hit = "mem_pct"
        else:  # flatline
            hit = METRICS[int(rng.integers(len(METRICS)))]
            m[hit][w] = m[hit][s]
        is_anomaly[w], a_type[w], a_id[w], a_metric[w] = 1, kind, event_id, hit

    return pd.DataFrame(
        {
            "timestamp": pd.date_range(START, periods=n, freq="min"),
            **m,
            "is_anomaly": is_anomaly,
            "anomaly_type": a_type,
            "anomaly_id": a_id,
            "anomaly_metric": a_metric,
        }
    )
