"""metrics-mcp over a real MCP session, in-process (pattern from the SDK testing docs).

The client talks JSON-RPC to the server exactly like Claude Desktop or our agents would,
just without a subprocess. So this tests schemas, validation and error handling too.
"""

import numpy as np
import pandas as pd
import pytest
from mcp import Client

from irc.mcp_servers.metrics.server import build_server
from irc.mcp_servers.metrics.source import MetricsSource
from irc.ml.features import FEATURE_COLUMNS
from irc.ml.generate import generate_metrics
from irc.ml.model import AnomalyModel, anomaly_score, train_isolation_forest

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(scope="module")
def raw() -> pd.DataFrame:
    return generate_metrics(days=4, seed=7)


@pytest.fixture(scope="module")
def server(raw):
    source = MetricsSource(raw)
    X = source.features.dropna()
    forest = train_isolation_forest(X, n_estimators=50, random_state=0)
    threshold = float(np.quantile(anomaly_score(forest, X), 0.97))
    return build_server(source, AnomalyModel(forest, threshold, FEATURE_COLUMNS))


@pytest.fixture
async def client(server):
    async with Client(server, raise_exceptions=True) as c:
        yield c


def _ts(t) -> str:
    return pd.Timestamp(t).isoformat(timespec="minutes")


async def test_tools_are_listed_with_schemas(client) -> None:
    tools = {t.name: t for t in (await client.list_tools()).tools}
    assert set(tools) == {"get_metrics", "score_anomaly"}
    props = tools["get_metrics"].input_schema["properties"]
    assert props["minutes"]["maximum"] == 1440
    assert tools["score_anomaly"].annotations.read_only_hint is True
    assert tools["score_anomaly"].output_schema is not None  # structured output


async def test_get_metrics_returns_window_ending_at_end(client, raw) -> None:
    end = raw["timestamp"].iloc[3000]
    res = await client.call_tool("get_metrics", {"minutes": 10, "end": _ts(end)})
    assert not res.is_error
    data = res.structured_content
    assert len(data["points"]) == 10
    assert data["end"] == _ts(end)
    assert data["points"][-1]["cpu_pct"] == pytest.approx(raw["cpu_pct"].iloc[3000])
    assert "is_anomaly" not in data["points"][0]  # labels never leak to agents


async def test_score_anomaly_flags_a_known_spike(client, raw) -> None:
    spikes = raw[(raw["anomaly_type"] == "spike") & (raw.index > 1500)]
    assert not spikes.empty
    end = spikes["timestamp"].iloc[-1]
    res = await client.call_tool("score_anomaly", {"minutes": 30, "end": _ts(end)})
    report = res.structured_content
    assert report["is_anomalous"] is True
    assert report["flagged_minutes"] >= 1
    assert report["max_score"] >= report["threshold"]


async def test_first_day_has_no_scores(client, raw) -> None:
    """season_diff needs 24h of history, so day-1 minutes cannot be scored."""
    res = await client.call_tool("score_anomaly", {"minutes": 60, "end": _ts(raw.timestamp[100])})
    report = res.structured_content
    assert report["minutes_scored"] == 0
    assert report["max_score"] is None and report["is_anomalous"] is False


@pytest.mark.parametrize(
    "args",
    [
        {"minutes": 0},  # schema: ge=1
        {"minutes": 99999},  # schema: le=1440
        {"end": "not a date"},
        {"end": "1999-01-01T00:00"},  # outside the data range
    ],
)
async def test_bad_input_is_a_tool_error_not_a_crash(client, args) -> None:
    res = await client.call_tool("get_metrics", args)
    assert res.is_error is True  # the LLM sees the message and can retry with fixed args
