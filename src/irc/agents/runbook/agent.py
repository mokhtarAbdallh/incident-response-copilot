"""Runbook Agent (A2A server). Finds the right runbook via runbooks-mcp (hybrid RAG).

Run:  uv run python -m irc.agents.runbook      (spawns runbooks-mcp; needs make up + ingest)
Card: http://127.0.0.1:9102/.well-known/agent-card.json
"""

from __future__ import annotations

from typing import Any

from a2a.server.tasks import TaskUpdater
from a2a.types import AgentSkill, Task
from starlette.applications import Starlette

from irc.agents.a2a_common import JSON, JsonExecutor, agent_card, build_app
from irc.agents.mcp_link import McpLink
from irc.common.models import RunbookCandidate, RunbookFinding, RunbookRequest

SKILL = AgentSkill(
    id="find_runbook",
    name="Find runbook",
    description=(
        "Given an alert or symptom text, returns the top-k matching runbooks (hybrid BM25 + "
        "vector search) and the full text of the best one."
    ),
    tags=["rag", "runbooks", "search"],
    examples=['{"query": "pods restarting with exit code 137", "k": 3}'],
    input_modes=[JSON],
    output_modes=[JSON],
)


def card(url: str):
    return agent_card("Runbook Agent", "Retrieves runbooks for an incident.", url, [SKILL])


class RunbookExecutor(JsonExecutor):
    def __init__(self, link: McpLink) -> None:
        self.link = link

    async def handle(self, data: dict[str, Any], task: Task, updater: TaskUpdater) -> None:
        req = RunbookRequest.model_validate(data)
        await self.progress(updater, "searching runbooks")
        res = await self.link.call("search_runbooks", {"query": req.query, "k": req.k})
        candidates = [RunbookCandidate.model_validate(h) for h in res["hits"]]
        top = candidates[0].runbook_id if candidates else None
        markdown = None
        if top:
            await self.progress(updater, f"reading runbook {top}")
            markdown = (await self.link.call("get_runbook", {"runbook_id": top}))["markdown"]
        await self.finish(
            updater,
            RunbookFinding(candidates=candidates, top_runbook_id=top, top_markdown=markdown),
        )


def create_app(link: McpLink, url: str, lifespan=None) -> Starlette:
    return build_app(card(url), RunbookExecutor(link), lifespan)


def main() -> None:
    from irc.agents.serve import link_lifespan, serve, stdio
    from irc.common.config import get_settings

    port = get_settings().runbook_agent_port
    link = McpLink(stdio("irc.mcp_servers.runbooks"))
    serve(create_app(link, f"http://127.0.0.1:{port}/", link_lifespan(link)), port)
