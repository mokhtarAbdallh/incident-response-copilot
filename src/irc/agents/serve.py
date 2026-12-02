"""Run one agent as a real HTTP server: its own MCP subprocess + uvicorn."""

from __future__ import annotations

import logging
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

import uvicorn
from mcp import StdioServerParameters
from starlette.applications import Starlette

from irc.agents.mcp_link import McpLink


def stdio(module: str) -> StdioServerParameters:
    """Launch an MCP server module with the same Python interpreter (and .venv)."""
    return StdioServerParameters(command=sys.executable, args=["-m", module])


def link_lifespan(link: McpLink) -> Callable[[Starlette], object]:
    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with link.running():
            yield

    return lifespan


def serve(app: Starlette, port: int) -> None:
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host="127.0.0.1", port=port)
