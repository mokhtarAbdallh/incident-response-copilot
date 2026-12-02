"""2-minute demo: start the three A2A agents as real servers, then triage one alert.

Reproduce:  make up && make demo          (first run: make ingest && make eval)
            make demo ARGS=--reject       (non-interactive)
            make demo ARGS="data/alerts/demo_injection.json --reject"

Each agent is its own process on its own port; the Anomaly and Runbook agents each spawn
their MCP server as a stdio subprocess. Logs go to data/generated/logs/.
"""

from __future__ import annotations

import os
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


def agent_env() -> dict[str, str]:
    """Skip HuggingFace Hub network checks when the models are already in the local cache.

    sentence-transformers asks the Hub for file lists on every load, even when cached:
    slow, and it fails on flaky networks. Offline mode only if the cache really has them.
    """
    from huggingface_hub.constants import HF_HUB_CACHE

    from irc.common.config import get_settings

    s = get_settings()
    names = [s.embedding_model, s.reranker_model]
    cached = all((Path(HF_HUB_CACHE) / f"models--{n.replace('/', '--')}").is_dir() for n in names)
    return {**os.environ, "HF_HUB_OFFLINE": "1"} if cached else dict(os.environ)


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
        env = agent_env()
        print(f"  HuggingFace offline mode: {env.get('HF_HUB_OFFLINE') == '1'}")
        for name in AGENTS:
            log = (LOGS / f"{name}.log").open("w", encoding="utf-8")
            procs.append(
                subprocess.Popen(
                    [sys.executable, "-m", f"irc.agents.{name}"],
                    cwd=ROOT,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            )
        wait_for_cards([urls.anomaly, urls.runbook, urls.remediation])
        args = sys.argv[1:]
        alert = next((a for a in args if a.endswith(".json")), str(ALERT))
        rest = [a for a in args if a != alert]
        t0 = time.monotonic()
        cmd = [sys.executable, "-m", "irc.agents.triage", alert, *rest]
        code = subprocess.run(cmd, cwd=ROOT).returncode
        print(f"triage wall time: {time.monotonic() - t0:.0f}s")
        return code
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
