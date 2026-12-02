"""Smoke test: launch both MCP servers as real subprocesses over stdio and call every tool.

Reproduce:  make up && make mcp-smoke        (needs `make ingest` and `make eval` once)

This is the same path Claude Desktop or our Phase 4 agents use: spawn the server, do the
MCP handshake over stdin/stdout, list tools, call them. The in-memory pytest tests cover
logic; this covers process start-up, stdio framing, and "nothing printed to stdout".
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import pandas as pd
from mcp import Client, StdioServerParameters

from irc.ml.generate import generate_metrics

ROOT = Path(__file__).resolve().parents[1]


def params(module: str) -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", module], cwd=ROOT)


def show(label: str, result) -> None:
    status = "ERROR" if result.is_error else "ok"
    body = result.structured_content or result.content[0].text
    text = json.dumps(body)
    print(f"  {label}: {status}  {text[:300]}{'...' if len(text) > 300 else ''}")


async def metrics() -> None:
    df = generate_metrics()  # same seed as the server: pick a real incident + a calm hour
    test = df.iloc[int(len(df) * 0.8) :]
    spike = test[test.anomaly_type == "spike"].timestamp.iloc[0]
    calm = test[~test.is_anomaly.astype(bool)].timestamp.iloc[600]
    t0 = time.perf_counter()
    async with Client(params("irc.mcp_servers.metrics")) as c:
        print(f"metrics-mcp up in {time.perf_counter() - t0:.1f}s")
        print("  tools:", [t.name for t in (await c.list_tools()).tools])
        show("get_metrics(5m)", await c.call_tool("get_metrics", {"minutes": 5}))
        for name, end in [("labelled spike", spike), ("calm hour", calm)]:
            end_s = (end + pd.Timedelta(minutes=5)).isoformat()
            res = await c.call_tool("score_anomaly", {"minutes": 30, "end": end_s})
            show(f"score_anomaly({name})", res)
        show("bad input", await c.call_tool("get_metrics", {"minutes": 0}))


async def runbooks() -> None:
    t0 = time.perf_counter()
    async with Client(params("irc.mcp_servers.runbooks")) as c:
        print(f"runbooks-mcp up in {time.perf_counter() - t0:.1f}s")
        print("  tools:", [t.name for t in (await c.list_tools()).tools])
        t1 = time.perf_counter()
        q = {"query": "pods keep restarting, exit code 137"}
        show("search_runbooks", await c.call_tool("search_runbooks", q))
        print(f"  (first search incl. model load: {time.perf_counter() - t1:.1f}s)")
        t1 = time.perf_counter()
        show("search_runbooks", await c.call_tool("search_runbooks", {"query": "x509 expired"}))
        print(f"  (warm search: {1000 * (time.perf_counter() - t1):.0f}ms)")
        show("get_runbook", await c.call_tool("get_runbook", {"runbook_id": "oomkilled-pod"}))
        show("path traversal", await c.call_tool("get_runbook", {"runbook_id": "../../.env"}))


async def main() -> None:
    await metrics()
    await runbooks()


if __name__ == "__main__":
    asyncio.run(main())
