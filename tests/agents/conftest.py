"""Fixtures: a full in-process agent stack with small, fast MCP backends (no DB needed)."""

import numpy as np
import pandas as pd
import pytest

from irc.agents.local_stack import local_stack
from irc.mcp_servers.metrics.server import build_server as build_metrics
from irc.mcp_servers.metrics.source import MetricsSource
from irc.mcp_servers.runbooks.server import build_server as build_runbooks
from irc.ml.features import FEATURE_COLUMNS
from irc.ml.generate import generate_metrics
from irc.ml.model import AnomalyModel, anomaly_score, train_isolation_forest
from irc.rag.search import Hit


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="session")
def raw() -> pd.DataFrame:
    return generate_metrics(days=4, seed=7)


@pytest.fixture(scope="session")
def metrics_server(raw):
    source = MetricsSource(raw)
    X = source.features.dropna()
    forest = train_isolation_forest(X, n_estimators=50, random_state=0)
    threshold = float(np.quantile(anomaly_score(forest, X), 0.97))
    return build_metrics(source, AnomalyModel(forest, threshold, FEATURE_COLUMNS))


class StubSearcher:
    """Keyword stub: enough to exercise the agent plumbing without Postgres."""

    def search(self, query, mode="hybrid", k=3):
        ids = (
            ["memory-leak", "high-cpu", "disk-full"]
            if "memory" in query.lower()
            else [
                "high-cpu",
                "high-latency",
                "disk-full",
            ]
        )
        return [Hit(rid, rid, "Symptoms", "text", i + 1) for i, rid in enumerate(ids[:k])]


@pytest.fixture
def audit_log(tmp_path):
    return tmp_path / "audit.jsonl"


@pytest.fixture
async def triage(metrics_server, audit_log):
    async with local_stack(metrics_server, build_runbooks(StubSearcher), audit_log) as t:
        yield t


def ts(t) -> str:
    return pd.Timestamp(t).isoformat(timespec="minutes")


@pytest.fixture(scope="session")
def spike_time(raw) -> str:
    spikes = raw[(raw["anomaly_type"] == "spike") & (raw.index > 1500)]
    return ts(spikes["timestamp"].iloc[-1])


@pytest.fixture(scope="session")
def calm_time(raw) -> str:
    """A minute whose whole preceding 30 min window is label-normal (and past day 1)."""
    normal = ~raw["is_anomaly"].astype(bool)
    calm = normal.rolling(60).sum() == 60
    return ts(raw.loc[calm & (raw.index > 2000), "timestamp"].iloc[0])
