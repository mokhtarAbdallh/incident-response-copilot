"""Run every eval script in this folder (files named eval_*.py), in name order.

Each eval script is responsible for printing its own metrics and writing its report
(e.g. eval/anomaly_report.md). This runner just discovers and executes them, and fails
if any of them fails.
"""

import subprocess
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).parent


def main() -> int:
    scripts = sorted(EVAL_DIR.glob("eval_*.py"))
    if not scripts:
        print("No evals yet (eval/eval_*.py). First one arrives in Phase 1.")
        return 0
    failed = []
    for script in scripts:
        print(f"\n=== {script.name} ===", flush=True)
        if subprocess.run([sys.executable, str(script)]).returncode != 0:
            failed.append(script.name)
    if failed:
        print(f"\nFAILED: {', '.join(failed)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
