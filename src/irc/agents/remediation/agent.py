"""Remediation Agent (A2A server). Proposes a fix and WAITS for a human. Never auto-executes.

Run:  uv run python -m irc.agents.remediation
Card: http://127.0.0.1:9103/.well-known/agent-card.json

Two-turn A2A task (multi-turn via INPUT_REQUIRED):
  turn 1  RemediationRequest -> proposal artifact, task state INPUT_REQUIRED
  turn 2  Decision (same task_id/context_id) -> COMPLETED with RemediationOutcome

Safety design (Phase 5):
1. The action comes ONLY from the runbook's "Remediation proposal" section (human-reviewed
   text in git), never from the alert text, which an attacker may control.
2. The rationale shown to the approver is built from structured fields only (service,
   metric, score, runbook id), so injected alert prose cannot dress up a proposal.
3. Execution requires a `Decision` message on the SAME pending task. Turn-1 payloads are
   strict (`extra="forbid"`): a smuggled "decision": "approve" is rejected, not obeyed.
4. No proposal without a confirmed anomaly (defense in depth: triage already checks).
5. "Execution" is a dry run written to an append-only audit log. There is no code path
   that runs a shell command.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from a2a.helpers import new_data_part, new_message
from a2a.server.tasks import TaskUpdater
from a2a.types import AgentSkill, Task
from starlette.applications import Starlette

from irc.agents.a2a_common import JSON, BadInput, JsonExecutor, agent_card, build_app
from irc.common.models import Decision, Proposal, RemediationOutcome, RemediationRequest
from irc.rag.chunking import split_sections

AUDIT_LOG = Path(__file__).resolve().parents[4] / "data" / "generated" / "audit.jsonl"

SKILL = AgentSkill(
    id="propose_remediation",
    name="Propose remediation (human approval required)",
    description=(
        "Turns a confirmed anomaly + runbook into a concrete action with risk and rollback, "
        "then waits (INPUT_REQUIRED) for a human decision: "
        '{"decision": "approve"|"reject", "approver": "..."} on the same task.'
    ),
    tags=["remediation", "human-in-the-loop"],
    examples=['{"alert": {...}, "anomaly": {...}, "runbook": {...}}'],
    input_modes=[JSON],
    output_modes=[JSON],
)
FIELD = re.compile(r"^-\s*(Action|Risk|Rollback):\s*(.+)$", re.MULTILINE)


def card(url: str):
    return agent_card(
        "Remediation Agent",
        "Proposes runbook-based fixes; executes only after explicit human approval.",
        url,
        [SKILL],
    )


def proposal_from_runbook(runbook_id: str, markdown: str) -> dict[str, str]:
    sections = dict(split_sections(markdown)[1])
    body = sections.get("Remediation proposal")
    if body is None:
        raise BadInput(f"runbook {runbook_id} has no 'Remediation proposal' section")
    fields = {k.lower(): v.strip() for k, v in FIELD.findall(body)}
    missing = {"action", "risk", "rollback"} - fields.keys()
    if missing:
        raise BadInput(f"runbook {runbook_id} proposal is missing {sorted(missing)}")
    return fields


class RemediationExecutor(JsonExecutor):
    def __init__(self, audit_log: Path = AUDIT_LOG) -> None:
        self.audit_log = audit_log
        self.pending: dict[str, Proposal] = {}  # task_id -> proposal awaiting a human

    async def handle(self, data: dict[str, Any], task: Task, updater: TaskUpdater) -> None:
        if task.id in self.pending:
            await self._decide(Decision.model_validate(data), task, updater)
        else:
            await self._propose(RemediationRequest.model_validate(data), updater)

    async def _propose(self, req: RemediationRequest, updater: TaskUpdater) -> None:
        if not req.anomaly.is_anomalous:
            raise BadInput("no confirmed anomaly: refusing to propose a remediation")
        rid, md = req.runbook.top_runbook_id, req.runbook.top_markdown
        if not rid or not md:
            raise BadInput("no runbook selected")
        fields = proposal_from_runbook(rid, md)
        proposal = Proposal(
            runbook_id=rid,
            rationale=(
                f"service={req.alert.service} suspect_metric={req.anomaly.suspect_metric} "
                f"anomaly_score={req.anomaly.max_score} (threshold {req.anomaly.threshold}), "
                f"{req.anomaly.flagged_minutes} anomalous minutes; runbook={rid}"
            ),
            **fields,
        )
        self.pending[updater.task_id] = proposal
        await updater.add_artifact(
            [new_data_part(proposal.model_dump(mode="json"))], name="proposal"
        )
        question = new_message(
            [
                new_data_part(
                    {
                        "question": "Approve this remediation?",
                        "reply_with": {"decision": "approve|reject", "approver": "<name>"},
                    }
                )
            ],
            task_id=updater.task_id,
            context_id=updater.context_id,
        )
        await updater.requires_input(question)  # task pauses here; no timeout = no auto-approve

    async def _decide(self, decision: Decision, task: Task, updater: TaskUpdater) -> None:
        proposal = self.pending.pop(task.id)
        executed = decision.decision == "approve"
        detail = "rejected by human; nothing executed"
        if executed:
            self._audit(task, proposal, decision)
            detail = f"dry-run executed and recorded in {self.audit_log.name}: {proposal.action}"
        await self.finish(
            updater,
            RemediationOutcome(
                proposal=proposal,
                decision=decision.decision,
                approver=decision.approver,
                executed=executed,
                detail=detail,
            ),
        )

    def _audit(self, task: Task, proposal: Proposal, decision: Decision) -> None:
        self.audit_log.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"),
            "task_id": task.id,
            "approver": decision.approver,
            "comment": decision.comment,
            "mode": "dry-run",
            **proposal.model_dump(),
        }
        with self.audit_log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


def create_app(url: str, audit_log: Path = AUDIT_LOG) -> Starlette:
    return build_app(card(url), RemediationExecutor(audit_log))


def main() -> None:
    from irc.agents.serve import serve
    from irc.common.config import get_settings

    port = get_settings().remediation_agent_port
    serve(create_app(f"http://127.0.0.1:{port}/"), port)
