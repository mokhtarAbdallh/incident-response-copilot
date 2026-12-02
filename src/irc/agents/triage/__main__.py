"""Triage CLI: the human-in-the-loop front end.

Usage (agents must be running: make agents):
  uv run python -m irc.agents.triage data/alerts/demo_cpu_spike.json            # asks y/N
  uv run python -m irc.agents.triage data/alerts/demo_cpu_spike.json --reject   # scripted

The approval prompt is the ONLY place a Decision is created, and it reads from the
terminal (a human), never from any agent output.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
from pathlib import Path

import httpx

from irc.agents.triage.orchestrator import AgentUrls, Triage
from irc.common.models import Alert


def _print_report(report) -> None:
    a = report.anomaly
    print(f"\nALERT  {report.alert.id}  {report.alert.service}: {report.alert.title}")
    print(
        f"ANOMALY  {'CONFIRMED' if a.is_anomalous else 'not confirmed'}  "
        f"score={a.max_score} threshold={a.threshold} flagged={a.flagged_minutes}/"
        f"{a.minutes_scored} min  suspect={a.suspect_metric}"
    )
    print(f"RUNBOOKS {', '.join(report.runbook_candidates)}")
    print(f"LATENCY  {', '.join(f'{k} {v:.0f} ms' for k, v in report.latency_ms.items())}")
    if report.proposal:
        p = report.proposal
        print("\nPROPOSED REMEDIATION (nothing has been executed)")
        print(f"  action:    {p.action}\n  risk:      {p.risk}\n  rollback:  {p.rollback}")
        print(f"  rationale: {p.rationale}")
    else:
        print("\nNo confirmed anomaly: no remediation proposed. Check the runbook manually.")


async def run(alert_path: Path, mode: str, approver: str) -> int:
    alert = Alert.model_validate_json(alert_path.read_text(encoding="utf-8"))
    async with httpx.AsyncClient(timeout=600) as http:
        triage = Triage(AgentUrls.local(), http)
        print("discovered:", await triage.connect())
        report = await triage.handle(alert)
        _print_report(report)
        if report.pending is None:
            return 0
        if mode == "ask":
            answer = input(f"\nApprove as {approver!r}? [y/N] ").strip().lower()
            approve = answer in {"y", "yes"}
        else:
            approve = mode == "approve"
        outcome = await triage.decide(report.pending, approve, approver)
        print(f"\nDECISION {outcome.decision} by {outcome.approver}: {outcome.detail}")
        print(json.dumps({"executed": outcome.executed}))
        await triage.close()
    return 0


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("alert", type=Path)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--approve", action="store_const", const="approve", dest="mode")
    g.add_argument("--reject", action="store_const", const="reject", dest="mode")
    p.add_argument("--approver", default=getpass.getuser())
    args = p.parse_args()
    raise SystemExit(asyncio.run(run(args.alert, args.mode or "ask", args.approver)))


main()
