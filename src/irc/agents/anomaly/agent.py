"""Anomaly Agent (A2A server). Confirms or rejects an alert using metrics-mcp.

Run:  uv run python -m irc.agents.anomaly      (spawns metrics-mcp over stdio)
Card: http://127.0.0.1:9101/.well-known/agent-card.json
"""

from __future__ import annotations

from typing import Any

from a2a.server.tasks import TaskUpdater
from a2a.types import AgentSkill, Task
from starlette.applications import Starlette

from irc.agents.a2a_common import JSON, JsonExecutor, agent_card, build_app
from irc.agents.mcp_link import McpLink
from irc.common.models import AnomalyFinding, AnomalyRequest

SKILL = AgentSkill(
    id="detect_anomaly",
    name="Detect anomaly",
    description=(
        "Scores the service metrics in the window before an alert with an Isolation Forest "
        "and says whether the alert is backed by anomalous data, and which metric looks worst."
    ),
    tags=["anomaly-detection", "metrics", "isolation-forest"],
    examples=['{"alert": {...}, "minutes": 30}'],
    input_modes=[JSON],
    output_modes=[JSON],
)


def card(url: str):
    return agent_card(
        "Anomaly Agent", "Checks metrics around an alert for real anomalies.", url, [SKILL]
    )


class AnomalyExecutor(JsonExecutor):
    def __init__(self, link: McpLink) -> None:
        self.link = link

    async def handle(self, data: dict[str, Any], task: Task, updater: TaskUpdater) -> None:
        req = AnomalyRequest.model_validate(data)
        await self.progress(updater, f"scoring {req.minutes} min up to {req.alert.timestamp}")
        out = await self.link.call(
            "score_anomaly", {"minutes": req.minutes, "end": req.alert.timestamp}
        )
        await self.finish(updater, AnomalyFinding.model_validate(out))


def create_app(link: McpLink, url: str, lifespan=None) -> Starlette:
    return build_app(card(url), AnomalyExecutor(link), lifespan)


def main() -> None:
    from irc.agents.serve import link_lifespan, serve, stdio
    from irc.common.config import get_settings

    port = get_settings().anomaly_agent_port
    link = McpLink(stdio("irc.mcp_servers.metrics"))
    serve(create_app(link, f"http://127.0.0.1:{port}/", link_lifespan(link)), port)
