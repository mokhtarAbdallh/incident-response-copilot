"""metrics-mcp: exposes metrics + the Phase 1 anomaly model as MCP tools.

Run (stdio):     uv run python -m irc.mcp_servers.metrics
Inspect:         make inspect-metrics

SDK: `mcp` 2.x, `MCPServer` (renamed from v1 `FastMCP`). Tool input schemas come from the
type hints, output schemas from the Pydantic return types ("structured output"), and the
docstring becomes the description the LLM reads to decide when to call the tool.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

import pandas as pd
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from irc.mcp_servers.metrics.source import MetricsSource
from irc.ml.generate import METRICS
from irc.ml.model import AnomalyModel
from irc.ml.runs import flagged_runs

log = logging.getLogger(__name__)  # stdio servers must never print to stdout
MODEL_PATH = Path(__file__).resolve().parents[4] / "models" / "anomaly_iforest.joblib"
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True)

Minutes = Annotated[int, Field(ge=1, le=1440, description="Window length in minutes")]
End = Annotated[
    str | None,
    Field(description="ISO timestamp of the last minute, e.g. '2026-02-10T14:30'. Default: now"),
]


class MetricPoint(BaseModel):
    timestamp: str
    cpu_pct: float
    mem_pct: float
    latency_p95_ms: float
    error_rate: float


class MetricsWindow(BaseModel):
    start: str
    end: str
    points: list[MetricPoint]


class Incident(BaseModel):
    start: str
    end: str
    minutes: int
    peak_score: float
    suspect_metric: str


class AnomalyReport(BaseModel):
    start: str
    end: str
    minutes_scored: int = Field(description="Minutes with enough history to be scored")
    threshold: float
    max_score: float | None
    flagged_minutes: int
    is_anomalous: bool
    suspect_metric: str | None = Field(description="Heuristic: metric furthest from normal")
    incidents: list[Incident] | None = Field(description="None if grouping is unavailable")


def _ts(t: pd.Timestamp) -> str:
    return t.isoformat(timespec="minutes")


def _parse_end(end: str | None) -> pd.Timestamp | None:
    if end is None:
        return None
    try:
        return pd.Timestamp(end)
    except ValueError as exc:
        raise ToolError(f"bad 'end' timestamp {end!r}: {exc}") from exc


def build_server(source: MetricsSource, model: AnomalyModel) -> MCPServer:
    """Dependency injection: tests pass a small source + quickly trained model."""
    mcp = MCPServer(
        "metrics-mcp",
        instructions="Read service metrics and score them for anomalies. Read-only.",
    )

    def window(end: str | None, minutes: int) -> pd.Index:
        try:
            return source.window_index(_parse_end(end), minutes)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    @mcp.tool(annotations=READ_ONLY)
    def get_metrics(minutes: Minutes = 30, end: End = None) -> MetricsWindow:
        """Raw per-minute metrics (cpu_pct, mem_pct, latency_p95_ms, error_rate) for the
        `minutes` minutes ending at `end`. Use to look at what happened around an alert."""
        rows = source.frame.iloc[window(end, minutes)]
        points = [
            MetricPoint(timestamp=_ts(r.timestamp), **{m: float(getattr(r, m)) for m in METRICS})
            for r in rows.itertuples()
        ]
        return MetricsWindow(start=points[0].timestamp, end=points[-1].timestamp, points=points)

    @mcp.tool(annotations=READ_ONLY)
    def score_anomaly(minutes: Minutes = 60, end: End = None) -> AnomalyReport:
        """Score the `minutes` minutes ending at `end` with the trained Isolation Forest.
        Returns how many minutes cross the alert threshold, grouped into incidents, and
        which metric looks most abnormal. Use to confirm or reject an alert."""
        idx = window(end, minutes)
        feats = source.features.iloc[idx]
        valid = feats.notna().all(axis=1).to_numpy()
        scores = pd.Series(float("nan"), index=idx)
        if valid.any():
            scores[valid] = model.score(feats[valid])
        flags = (scores >= model.threshold).tolist()  # NaN >= x is False
        ts = source.frame["timestamp"].iloc[idx]

        try:
            runs = flagged_runs(flags, scores.fillna(0.0).tolist())
            incidents = [
                Incident(
                    start=_ts(ts.iloc[r.start]),
                    end=_ts(ts.iloc[r.end]),
                    minutes=r.end - r.start + 1,
                    peak_score=round(float(scores.iloc[r.peak]), 4),
                    suspect_metric=source.suspect_metric(idx[r.peak]),
                )
                for r in runs
            ]
        except NotImplementedError:  # Phase 3 TODO not done yet: degrade, don't crash
            incidents = None

        has_score = bool(valid.any())
        peak_row = int(scores.idxmax()) if has_score else None
        return AnomalyReport(
            start=_ts(ts.iloc[0]),
            end=_ts(ts.iloc[-1]),
            minutes_scored=int(valid.sum()),
            threshold=round(model.threshold, 4),
            max_score=round(float(scores.max()), 4) if has_score else None,
            flagged_minutes=int(sum(flags)),
            is_anomalous=any(flags),
            suspect_metric=source.suspect_metric(peak_row) if any(flags) else None,
            incidents=incidents,
        )

    return mcp


def main() -> None:
    logging.basicConfig(level=logging.INFO)  # basicConfig logs to stderr
    if not MODEL_PATH.exists():
        raise SystemExit(f"{MODEL_PATH} missing: run `make eval` once to train the model")
    source, model = MetricsSource.synthetic(), AnomalyModel.load(MODEL_PATH)
    log.info("metrics-mcp: %d minutes, %s .. %s", len(source.frame), source.first, source.last)
    build_server(source, model).run(transport="stdio")
