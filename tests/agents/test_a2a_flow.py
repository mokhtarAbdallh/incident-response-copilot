"""Phase 4: the agents over real A2A (JSON-RPC over in-memory HTTP) + real MCP sessions."""

import json

import httpx
import pytest
from a2a.types import TaskState

from irc.agents.a2a_common import status_text
from irc.agents.local_stack import URLS
from irc.common.models import Alert

pytestmark = pytest.mark.anyio


def alert(when: str, title="High CPU on checkout-api", description="") -> Alert:
    return Alert(
        id="t1", timestamp=when, service="checkout-api", title=title, description=description
    )


async def test_agent_card_is_discoverable_at_well_known_path() -> None:
    from irc.agents.remediation.agent import create_app

    app = create_app("http://remediation.local/")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://remediation.local"
    ) as http:
        res = await http.get("/.well-known/agent-card.json")
    card = res.json()
    assert res.status_code == 200
    assert card["skills"][0]["id"] == "propose_remediation"
    iface = card["supportedInterfaces"][0]
    assert iface["protocolBinding"] == "JSONRPC" and iface["protocolVersion"] == "1.0"


async def test_triage_discovers_all_three_agents(triage) -> None:
    assert {c.card.name for c in triage._clients().values()} == {
        "Anomaly Agent",
        "Runbook Agent",
        "Remediation Agent",
    }


async def test_no_data_no_anomaly_no_proposal(triage, raw) -> None:
    early = raw["timestamp"].iloc[100].isoformat(timespec="minutes")  # day 1: unscorable
    report = await triage.handle(alert(early))
    assert report.verdict == "no_anomaly"
    assert report.proposal is None and report.pending is None
    assert report.runbook_candidates[0] == "high-cpu"


async def test_spike_gets_runbook_proposal_and_waits_for_human(triage, spike_time, audit_log):
    report = await triage.handle(alert(spike_time))
    assert report.verdict == "awaiting_approval"
    assert report.anomaly.is_anomalous
    assert report.proposal.runbook_id == "high-cpu"
    assert report.proposal.action.startswith("scale deployment")  # verbatim from runbook
    assert report.pending.task_id
    assert not audit_log.exists()  # nothing executed while waiting


async def test_approve_executes_once_and_audits(triage, spike_time, audit_log) -> None:
    report = await triage.handle(alert(spike_time))
    outcome = await triage.decide(report.pending, approve=True, approver="alice")
    assert outcome.executed and outcome.approver == "alice"
    lines = audit_log.read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["task_id"] == report.pending.task_id


async def test_reject_executes_nothing(triage, spike_time, audit_log) -> None:
    report = await triage.handle(alert(spike_time))
    outcome = await triage.decide(report.pending, approve=False, approver="bob")
    assert not outcome.executed
    assert not audit_log.exists()


async def test_bad_payload_is_rejected_not_failed(triage) -> None:
    task = await triage.anomaly.send({"alert": {"id": "x"}})  # missing fields
    assert task.status.state == TaskState.TASK_STATE_REJECTED
    assert "rejected" in status_text(task)


async def test_request_without_a2a_version_header_is_refused(triage) -> None:
    """Spec: no A2A-Version header means 0.3; our servers only speak 1.0."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "SendMessage",
        "params": {
            "message": {
                "messageId": "m1",
                "role": "ROLE_USER",
                "parts": [{"data": {"query": "disk full"}}],
            }
        },
    }
    http = triage.runbook.http
    no_header = await http.post(URLS.runbook + "/", json=body, headers={"A2A-Version": ""})
    with_header = await http.post(URLS.runbook + "/", json=body, headers={"A2A-Version": "1.0"})
    assert "error" in no_header.json()
    assert "result" in with_header.json()
