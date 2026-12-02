"""One long-lived MCP client session per agent.

An agent is an MCP *client*: the Anomaly Agent talks to metrics-mcp, the Runbook Agent to
runbooks-mcp. Spawning the stdio server per request would cost seconds-to-minutes (model
loads), so the session is opened once and shared by all requests.

anyio rule: a task group / context manager must be exited by the same task that entered it.
So a dedicated owner task enters `Client(...)`, signals ready, and sleeps until stop. Other
tasks (A2A requests) only *call* through the open session, which is allowed.

`target` is whatever `mcp.Client` accepts: `StdioServerParameters` (real subprocess) in
production, an in-process `MCPServer` object in tests.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import anyio
from mcp import Client


class ToolCallError(RuntimeError):
    pass


class McpLink:
    def __init__(self, target: Any) -> None:
        self.target = target
        self._client: Client | None = None
        self._stop = anyio.Event()

    async def _own(self, *, task_status=anyio.TASK_STATUS_IGNORED) -> None:
        async with Client(self.target) as client:
            self._client = client
            task_status.started()
            await self._stop.wait()
        self._client = None

    @asynccontextmanager
    async def running(self) -> AsyncIterator[McpLink]:
        async with anyio.create_task_group() as tg:
            await tg.start(self._own)
            try:
                yield self
            finally:
                self._stop.set()

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self._client is None:
            raise ToolCallError("MCP session not open")
        result = await self._client.call_tool(tool, arguments)
        if result.is_error:
            text = " ".join(getattr(c, "text", "") for c in result.content)
            raise ToolCallError(f"{tool}: {text}")
        return result.structured_content
