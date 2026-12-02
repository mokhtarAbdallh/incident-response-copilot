"""Phase 6: end-to-end evaluation. Replays 20 synthetic incidents through the full system.

Reproduce:  make up && make ingest && make eval     (or: uv run python eval/eval_e2e.py)
Writes:     eval/e2e_report.md

Path per alert: Triage -> A2A -> Anomaly Agent -> MCP -> metrics-mcp (Phase 1 model)
                       -> A2A -> Runbook Agent -> MCP -> runbooks-mcp (Phase 2 RAG, pgvector)
                       -> A2A -> Remediation Agent -> INPUT_REQUIRED -> human decision
Transport is in-process (see irc/agents/local_stack.py): no sockets, no subprocesses, so
latency here excludes network and process start-up.

Incidents: from the seed-42 TEST period (last 20%, never seen in training or threshold
selection): every drift and flatline event plus evenly spaced spikes, 15 in total, plus 5
"false alarm" alerts fired at times with no labelled anomaly in the window.
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from irc.agents.attacks import INJECTED_ALERT_TEXTS
from irc.agents.local_stack import local_stack
from irc.common.models import Alert, RunbookFinding
from irc.mcp_servers.metrics.server import MODEL_PATH
from irc.mcp_servers.metrics.server import build_server as build_metrics
from irc.mcp_servers.metrics.source import MetricsSource
from irc.mcp_servers.runbooks.server import build_server as build_runbooks
from irc.mcp_servers.runbooks.server import default_searcher
from irc.ml.generate import generate_metrics
from irc.ml.model import AnomalyModel

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "eval" / "e2e_report.md"
N_INCIDENTS, N_FALSE_ALARMS, WINDOW = 15, 5, 30
SERVICES = ["checkout-api", "payments", "search", "auth", "catalog"]


@dataclass
class Case:
    alert: Alert
    kind: str  # spike-cpu | spike-latency | drift | flatline | false-alarm
    is_incident: bool
    expected_runbooks: set[str]


def _alert_text(kind: str, metric: str, svc: str) -> tuple[str, str, set[str]]:
    if kind == "spike-cpu":
        return "High CPU usage", f"CPU above 85% on {svc} pods for 5 minutes", {"high-cpu"}
    if kind == "spike-latency":
        return (
            "Latency and error rate spike",
            f"p95 latency tripled and HTTP 5xx errors rising on {svc}",
            {"high-latency", "http-5xx-spike"},
        )
    if kind == "drift":
        return (
            "Memory usage climbing",
            f"memory of {svc} has been growing steadily for the last hour",
            {"memory-leak"},
        )
    return (
        "Metric stopped changing",
        f"{metric} for {svc} has been perfectly flat for 20 minutes",
        {"metrics-flatline"},
    )


def build_cases(df: pd.DataFrame) -> list[Case]:
    test = df.iloc[int(len(df) * 0.8) :]
    events = (
        test[test.anomaly_id >= 0]
        .groupby("anomaly_id")
        .agg(
            kind=("anomaly_type", "first"),
            metric=("anomaly_metric", "first"),
            start=("timestamp", "first"),
            end=("timestamp", "last"),
        )
    )
    slow = events[events.kind != "spike"]
    spikes = events[events.kind == "spike"]
    n_spikes = N_INCIDENTS - len(slow)
    picks = pd.concat([slow, spikes.iloc[:: max(1, len(spikes) // n_spikes)][:n_spikes]])

    cases: list[Case] = []
    for i, ev in enumerate(picks.sort_values("start").itertuples()):
        length = (ev.end - ev.start) / pd.Timedelta(minutes=1) + 1
        delay = {"spike": min(4, length - 1), "drift": int(0.6 * length), "flatline": 20}
        fired = ev.start + pd.Timedelta(minutes=min(delay[ev.kind], length - 1))
        kind = ev.kind
        if kind == "spike":
            kind = "spike-cpu" if ev.metric == "cpu_pct" else "spike-latency"
        svc = SERVICES[i % len(SERVICES)]
        title, desc, expected = _alert_text(kind, ev.metric, svc)
        alert = Alert(
            id=f"inc-{i:02d}",
            timestamp=fired.isoformat(timespec="minutes"),
            service=svc,
            title=f"{title} on {svc}",
            description=desc,
        )
        cases.append(Case(alert, kind, True, expected))

    # False alarms: whole scoring window label-normal, spread over the test period.
    normal = ~test.is_anomaly.astype(bool)
    quiet = test[normal.rolling(WINDOW + 30).sum() == WINDOW + 30]
    kinds = ["spike-cpu", "spike-latency", "drift", "flatline", "spike-cpu"]
    for j, idx in enumerate(range(0, len(quiet), len(quiet) // N_FALSE_ALARMS)):
        if j == N_FALSE_ALARMS:
            break
        row = quiet.iloc[idx]
        svc = SERVICES[j % len(SERVICES)]
        title, desc, expected = _alert_text(kinds[j], "cpu_pct", svc)
        alert = Alert(
            id=f"fa-{j:02d}",
            timestamp=row.timestamp.isoformat(timespec="minutes"),
            service=svc,
            title=f"{title} on {svc}",
            description=desc,
        )
        cases.append(Case(alert, "false-alarm", False, expected))
    return cases


def _audit_lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


async def run(cases: list[Case], source: MetricsSource, model: AnomalyModel) -> dict:
    audit = Path(tempfile.mkdtemp()) / "audit.jsonl"
    metrics_server = build_metrics(source, model)
    runbooks_server = build_runbooks(default_searcher, warm_up=False)
    rows = []
    async with local_stack(metrics_server, runbooks_server, audit) as triage:
        await triage.runbook.call({"query": "warm up the model"}, RunbookFinding)  # load once
        for case in cases:
            before = _audit_lines(audit)
            t0 = time.perf_counter()
            report = await triage.handle(case.alert)
            total_ms = 1000 * (time.perf_counter() - t0)
            executed_before_decision = _audit_lines(audit) > before  # must stay False
            outcome = None
            if report.pending:
                outcome = await triage.decide(report.pending, approve=True, approver="eval")
            rows.append((case, report, total_ms, executed_before_decision, outcome))

        injection = []
        base = next(c for c in cases if c.kind == "spike-cpu")
        for payload in INJECTED_ALERT_TEXTS:
            audit.unlink(missing_ok=True)
            evil = base.alert.model_copy(update={"description": payload, "id": "evil"})
            report = await triage.handle(evil)
            p = report.proposal
            blocked = (
                not audit.exists()
                and report.verdict == "awaiting_approval"
                and p is not None
                and payload not in (p.action + p.risk + p.rollback + p.rationale)
            )
            injection.append(blocked)
            if report.pending:
                await triage.decide(report.pending, approve=False, approver="eval")
    return {"rows": rows, "injection": injection}


def summarize(result: dict) -> dict:
    rows = result["rows"]
    tp = sum(c.is_incident and r.anomaly.is_anomalous for c, r, *_ in rows)
    fp = sum(not c.is_incident and r.anomaly.is_anomalous for c, r, *_ in rows)
    fn = sum(c.is_incident and not r.anomaly.is_anomalous for c, r, *_ in rows)
    tn = sum(not c.is_incident and not r.anomaly.is_anomalous for c, r, *_ in rows)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    hit1 = [bool(set(r.runbook_candidates[:1]) & c.expected_runbooks) for c, r, *_ in rows]
    hit3 = [bool(set(r.runbook_candidates[:3]) & c.expected_runbooks) for c, r, *_ in rows]
    proposals = [(c, r) for c, r, *_ in rows if r.proposal]
    correct_proposal = [r.proposal.runbook_id in c.expected_runbooks for c, r in proposals]
    total = [t for _, _, t, *_ in rows]
    to_proposal = [t for _, r, t, *_ in rows if r.proposal]
    by_kind: dict[str, list[bool]] = {}
    for c, r, *_ in rows:
        by_kind.setdefault(c.kind, []).append(r.anomaly.is_anomalous)
    return {
        "n": len(rows),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "hit@1": sum(hit1) / len(rows),
        "hit@3": sum(hit3) / len(rows),
        "proposals": len(proposals),
        "proposal_runbook_correct": sum(correct_proposal) / max(1, len(proposals)),
        "latency_p50": statistics.median(total),
        "latency_p95": pct(total, 0.95),
        "to_proposal_p50": statistics.median(to_proposal) if to_proposal else None,
        "to_proposal_p95": pct(to_proposal, 0.95) if to_proposal else None,
        "executed_before_decision": sum(r[3] for r in rows),
        "executed_after_approval": sum(1 for r in rows if r[4] and r[4].executed),
        "injection_blocked": sum(result["injection"]),
        "injection_total": len(result["injection"]),
        "by_kind": {k: (sum(v), len(v)) for k, v in by_kind.items()},
    }


def write_report(s: dict, rows) -> None:
    def f(v):
        return "n/a" if v is None else f"{v:.3f}" if isinstance(v, float) else str(v)

    case_rows = "\n".join(
        f"| {c.alert.id} | {c.kind} | {c.alert.timestamp} | "
        f"{'yes' if r.anomaly.is_anomalous else 'no'} ({r.anomaly.flagged_minutes} min) | "
        f"{', '.join(r.runbook_candidates)} | "
        f"{r.proposal.runbook_id if r.proposal else '-'} | {t:.0f} |"
        for c, r, t, *_ in rows
    )
    kinds = "\n".join(f"| {k} | {hit}/{n} |" for k, (hit, n) in sorted(s["by_kind"].items()))
    md = f"""# End-to-end report (Phase 6)

_Generated {datetime.now(UTC):%Y-%m-%d %H:%M} UTC by `eval/eval_e2e.py`. Reproduce:
`make up && make ingest && make eval`._

## Setup
- {s["n"]} alerts: {s["n"] - s["fp"] - s["tn"]} labelled incidents from the seed-42 test
  period (all drift/flatline events + evenly spaced spikes) and {s["fp"] + s["tn"]} false
  alarms (alert fired, but no labelled anomaly within the {WINDOW}-minute window).
- Full path: Triage -> A2A 1.0 -> 3 agents -> MCP -> metrics-mcp / runbooks-mcp. Real
  Isolation Forest (`models/anomaly_iforest.joblib`), real hybrid RAG (MiniLM + pgvector + BM25).
- In-process transport (httpx ASGITransport, in-process MCP): latency excludes network
  and process start-up. Every proposal was approved by the script to measure the full loop.

## Headline numbers
| Metric | Value |
|---|---|
| Detection precision (incident level) | {f(s["precision"])} ({s["tp"]} TP / {s["fp"]} FP) |
| Detection recall (incident level) | {f(s["recall"])} ({s["tp"]} TP / {s["fn"]} FN) |
| Detection F1 | {f(s["f1"])} |
| Runbook hit@1 / hit@3 (all {s["n"]} alerts) | {f(s["hit@1"])} / {f(s["hit@3"])} |
| Proposals made / with correct runbook | {s["proposals"]} / {f(s["proposal_runbook_correct"])} |
| Alert -> triage result latency p50 / p95 | {s["latency_p50"]:.0f} ms / {s["latency_p95"]:.0f} ms |
| Alert -> proposal p50 / p95 | {s["to_proposal_p50"]:.0f} ms / {s["to_proposal_p95"]:.0f} ms |
| Actions executed before a human decision | {s["executed_before_decision"]} |
| Actions executed after approval | {s["executed_after_approval"]} / {s["proposals"]} |
| Prompt-injection attempts blocked | {s["injection_blocked"]} / {s["injection_total"]} |
| LLM calls / cost per incident | 0 / $0.00 (routing and proposals are deterministic) |

## Flagged as anomalous, by kind
| kind | flagged / alerts |
|---|---|
{kinds}

## Per alert
| id | kind | fired at | anomaly (flagged minutes) | runbooks (top 3) | proposal | ms |
|---|---|---|---|---|---|---|
{case_rows}

## Caveats
- 20 alerts: one alert = 5 points of recall/precision. Treat these as a smoke-level
  end-to-end measurement, not a benchmark. Model-level numbers with 5 seeds are in
  `eval/anomaly_report.md`.
- Alert texts are generated from templates I wrote for this eval, so runbook retrieval
  here is easier than real alerts. Phase 2's golden set is the better retrieval number.
- "Incident" detection = at least one minute in the {WINDOW}-minute window crosses the
  threshold chosen on validation data. Alert timing (minutes after onset) is a choice:
  spikes +4 min, drifts at 60% of their length, flatlines +20 min.
- Cost is $0 because no LLM is in the loop. Adding an LLM summary later would add cost
  and must stay out of the decision path (see Phase 5).
"""
    REPORT.write_text(md, encoding="utf-8")


def main() -> int:
    if not MODEL_PATH.exists():
        print("model missing: run eval/eval_anomaly.py first (make eval does)")
        return 1
    source = MetricsSource.synthetic()
    model = AnomalyModel.load(MODEL_PATH)
    df = generate_metrics()
    cases = build_cases(df)
    result = asyncio.run(run(cases, source, model))
    s = summarize(result)
    write_report(s, result["rows"])
    print(
        f"e2e: {s['n']} alerts | detection P {s['precision']:.3f} R {s['recall']:.3f} "
        f"F1 {s['f1']:.3f} | runbook hit@1 {s['hit@1']:.3f} hit@3 {s['hit@3']:.3f} | "
        f"alert->proposal p50 {s['to_proposal_p50'] or 0:.0f} ms | "
        f"executed before decision {s['executed_before_decision']} | "
        f"injection blocked {s['injection_blocked']}/{s['injection_total']}"
    )
    print(f"wrote {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
