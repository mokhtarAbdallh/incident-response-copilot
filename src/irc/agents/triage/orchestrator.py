"""Triage Agent: the A2A client / orchestrator.

Flow for one alert:
  1. Discover the three agents via their Agent Cards and check they offer the skills we need.
  2. Ask Anomaly Agent and Runbook Agent IN PARALLEL (independent questions -> lower latency).
  3. No confirmed anomaly -> stop: report "no_anomaly" (a human still sees the runbook hint).
  4. Confirmed -> Remediation Agent returns a proposal and the task pauses (INPUT_REQUIRED).
  5. A human decides; `decide()` continues the SAME task with a Decision message.

Triage is deterministic code, not an LLM: routing decisions are made on structured fields
(is_anomalous, task states), so no alert text can talk the system into acting.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Literal

import httpx
from a2a.types import TaskState
from pydantic import BaseModel

from irc.agents.a2a_common import AgentClient, AgentError, result_data, status_text
from irc.common.models import (
    Alert,
    AnomalyFinding,
    AnomalyRequest,
    Decision,
    Proposal,
    RemediationOutcome,
    RemediationRequest,
    RunbookFinding,
    RunbookRequest,
)

REQUIRED_SKILLS = {
    "anomaly": "detect_anomaly",
    "runbook": "find_runbook",
    "remediation": "propose_remediation",
}


@dataclass(frozen=True)
class AgentUrls:
    anomaly: str
    runbook: str
    remediation: str

    @classmethod
    def local(cls) -> AgentUrls:
        from irc.common.config import get_settings

        s = get_settings()
        return cls(
            f"http://127.0.0.1:{s.anomaly_agent_port}",
            f"http://127.0.0.1:{s.runbook_agent_port}",
            f"http://127.0.0.1:{s.remediation_agent_port}",
        )


class PendingTask(BaseModel):
    task_id: str
    context_id: str


class TriageReport(BaseModel):
    alert: Alert
    verdict: Literal["no_anomaly", "awaiting_approval"]
    anomaly: AnomalyFinding
    runbook_candidates: list[str]
    proposal: Proposal | None = None
    pending: PendingTask | None = None
    latency_ms: dict[str, float]


class Triage:
    def __init__(self, urls: AgentUrls, http: httpx.AsyncClient) -> None:
        self.anomaly = AgentClient(urls.anomaly, http)
        self.runbook = AgentClient(urls.runbook, http)
        self.remediation = AgentClient(urls.remediation, http)

    async def connect(self) -> dict[str, str]:
        """Discovery: fetch every Agent Card and verify the skill we depend on exists."""
        names = {}
        for role, client in self._clients().items():
            card = await client.connect()
            skills = {s.id for s in card.skills}
            if REQUIRED_SKILLS[role] not in skills:
                raise RuntimeError(f"{card.name} lacks skill {REQUIRED_SKILLS[role]!r}")
            names[role] = card.name
        return names

    def _clients(self) -> dict[str, AgentClient]:
        return {"anomaly": self.anomaly, "runbook": self.runbook, "remediation": self.remediation}

    async def handle(self, alert: Alert) -> TriageReport:
        t0 = time.perf_counter()
        anomaly, runbook = await asyncio.gather(
            self.anomaly.call(AnomalyRequest(alert=alert).model_dump(), AnomalyFinding),
            self.runbook.call(RunbookRequest(query=alert.query()).model_dump(), RunbookFinding),
        )
        t1 = time.perf_counter()
        report = dict(
            alert=alert,
            anomaly=anomaly,
            runbook_candidates=[c.runbook_id for c in runbook.candidates],
        )
        if not anomaly.is_anomalous:
            return TriageReport(
                verdict="no_anomaly", latency_ms={"diagnose": 1000 * (t1 - t0)}, **report
            )

        req = RemediationRequest(alert=alert, anomaly=anomaly, runbook=runbook)
        task = await self.remediation.send(req.model_dump(mode="json"))
        t2 = time.perf_counter()
        if task.status.state != TaskState.TASK_STATE_INPUT_REQUIRED:
            raise AgentError("Remediation Agent", task, status_text(task))
        return TriageReport(
            verdict="awaiting_approval",
            proposal=Proposal.model_validate(result_data(task, "proposal")),
            pending=PendingTask(task_id=task.id, context_id=task.context_id),
            latency_ms={"diagnose": 1000 * (t1 - t0), "propose": 1000 * (t2 - t1)},
            **report,
        )

    async def decide(
        self, pending: PendingTask, approve: bool, approver: str, comment: str = ""
    ) -> RemediationOutcome:
        decision = Decision(
            decision="approve" if approve else "reject", approver=approver, comment=comment
        )
        return await self.remediation.call(
            decision.model_dump(),
            RemediationOutcome,
            task_id=pending.task_id,
            context_id=pending.context_id,
        )

    async def close(self) -> None:
        for client in self._clients().values():
            await client.close()
