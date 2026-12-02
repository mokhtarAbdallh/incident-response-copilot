"""Data contracts between agents. Every A2A message/artifact payload is one of these.

Agents exchange JSON (A2A DataParts), and each side re-validates with Pydantic. That way a
malformed or malicious payload fails loudly at the boundary instead of deep inside logic.
`extra="forbid"` on inputs: unknown fields (e.g. a smuggled `"decision": "approve"` inside an
alert) are rejected, not silently ignored.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Alert(Strict):
    """What a monitoring system (Prometheus Alertmanager, Datadog, ...) would send."""

    id: str = Field(min_length=1, max_length=64)
    timestamp: str = Field(description="ISO time the alert fired")
    service: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)

    def query(self) -> str:
        """Text used to search runbooks."""
        return f"{self.title}. {self.description}".strip()[:500]


class AnomalyRequest(Strict):
    alert: Alert
    minutes: int = Field(default=30, ge=5, le=240)


class AnomalyFinding(BaseModel):
    is_anomalous: bool
    flagged_minutes: int
    minutes_scored: int
    max_score: float | None
    threshold: float
    suspect_metric: str | None
    incidents: list[dict] | None = None


class RunbookRequest(Strict):
    query: str = Field(min_length=3, max_length=500)  # runbooks-mcp limit
    k: int = Field(default=3, ge=1, le=5)


class RunbookCandidate(BaseModel):
    rank: int
    runbook_id: str
    title: str
    section: str


class RunbookFinding(BaseModel):
    candidates: list[RunbookCandidate]
    top_runbook_id: str | None
    top_markdown: str | None = Field(default=None, description="Full text of the top runbook")


class RemediationRequest(Strict):
    alert: Alert
    anomaly: AnomalyFinding
    runbook: RunbookFinding


class Proposal(BaseModel):
    """What a human approves. Taken from the runbook (reviewed by humans), never invented."""

    runbook_id: str
    action: str
    risk: str
    rollback: str
    rationale: str


class Decision(Strict):
    """The ONLY message that can move a proposal forward. Sent by a human via the triage CLI."""

    decision: Literal["approve", "reject"]
    approver: str = Field(min_length=1, max_length=64)
    comment: str = Field(default="", max_length=500)


class RemediationOutcome(BaseModel):
    proposal: Proposal
    decision: Literal["approve", "reject"]
    approver: str
    executed: bool
    detail: str
