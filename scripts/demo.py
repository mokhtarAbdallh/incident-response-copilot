"""2-minute demo: start the three A2A agents as real servers, then triage one alert.

Reproduce:  make up && make demo          (first run: make ingest && make eval)
            make demo ARGS=--reject       (non-interactive)

Each agent is its own process on its own port; the Anomaly and Runbook agents each spawn
their MCP server as a stdio subprocess. Logs go to data/generated/logs/.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import httpx

from irc.agents.triage.orchestrator import AgentUrls

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "data" / "generated" / "logs"
ALERT = ROOT / "data" / "alerts" / "demo_cpu_spike.json"
AGENTS = ["anomaly", "runbook", "remediation"]


def wait_for_cards(urls: list[str], timeout_s: float = 900) -> None:
    deadline = time.monotonic() + timeout_s
    pending = set(urls)
    while pending and time.monotonic() < deadline:
        for url in list(pending):
            try:
                if httpx.get(url + "/.well-known/agent-card.json", timeout=2).status_code == 200:
                    print(f"  up: {url}")
                    pending.discard(url)
            except httpx.HTTPError:
                pass
        time.sleep(2)
    if pending:
        raise SystemExit(f"agents not up after {timeout_s:.0f}s: {sorted(pending)} (see {LOGS})")


def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    urls = AgentUrls.local()
    procs = []
    try:
        print("starting agents (first start can take minutes: model loads)...")
        for name in AGENTS:
            log = (LOGS / f"{name}.log").open("w", encoding="utf-8")
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-m", f"irc.agents.{name}"],
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            )
        wait_for_cards([urls.anomaly, urls.runbook, urls.remediation])
        cmd = [sys.executable, "-m", "irc.agents.triage", str(ALERT), *sys.argv[1:]]
        return subprocess.run(cmd, cwd=ROOT).returncode
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    sys.exit(main())
