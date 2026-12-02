"""Wire all agents together in ONE process, for tests and the end-to-end eval.

Everything still speaks the real protocols: Triage -> (HTTP JSON-RPC, A2A 1.0) -> agents ->
(MCP) -> tool servers. Only the transport is in-memory: httpx `ASGITransport` instead of
sockets, and in-process MCP servers instead of stdio subprocesses. Same messages, same
validation, no ports, no 5-minute model loads per subprocess.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx

from irc.agents.anomaly import agent as anomaly_agent
from irc.agents.mcp_link import McpLink
from irc.agents.remediation import agent as remediation_agent
from irc.agents.runbook import agent as runbook_agent
from irc.agents.triage.orchestrator import AgentUrls, Triage

URLS = AgentUrls("http://anomaly.local", "http://runbook.local", "http://remediation.local")


@asynccontextmanager
async def local_stack(
    metrics_target: Any, runbooks_target: Any, audit_log: Path
) -> AsyncIterator[Triage]:
    anomaly_link, runbook_link = McpLink(metrics_target), McpLink(runbooks_target)
    apps = {
        URLS.anomaly: anomaly_agent.create_app(anomaly_link, URLS.anomaly + "/"),
        URLS.runbook: runbook_agent.create_app(runbook_link, URLS.runbook + "/"),
        URLS.remediation: remediation_agent.create_app(URLS.remediation + "/", audit_log),
    }
    mounts = {url: httpx.ASGITransport(app=app) for url, app in apps.items()}
    async with (
        anomaly_link.running(),
        runbook_link.running(),
        httpx.AsyncClient(mounts=mounts, timeout=None) as http,
    ):
        triage = Triage(URLS, http)
        await triage.connect()
        try:
            yield triage
        finally:
            await triage.close()
