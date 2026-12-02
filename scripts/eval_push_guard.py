"""Replay labeled hook inputs and grade decisions. Never execute dataset commands."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def evaluate(case, handler):
    event = {
        "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(ROOT),
        "tool_input": {case.get("field", "command"): case["command"]},
    }
    # Only the configured hook runs; candidate commands are passed as JSON stdin.
    try:
        result = subprocess.run(
            ["sh", "-c", handler["command"]], input=json.dumps(event),
            text=True, capture_output=True, cwd=ROOT,
            timeout=handler.get("timeout", 10),
        )
        if result.returncode == 2:
            actual, reason = "deny", result.stderr.strip()
        elif result.returncode != 0:
            actual, reason = "error", result.stderr.strip()
        elif not result.stdout.strip():
            actual, reason = "allow", ""
        else:
            output = json.loads(result.stdout)["hookSpecificOutput"]
            if output.get("hookEventName") != "PreToolUse":
                raise ValueError("Invalid hook event in response")
            actual = output["permissionDecision"]
            reason = output.get("permissionDecisionReason", "")
            if actual not in ("allow", "deny") or (actual == "deny" and not reason):
                raise ValueError("Invalid decision or missing denial reason")
    except (subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as error:
        actual, reason = "error", str(error)
    return {**case, "actual": actual, "passed": actual == case["expected"], "reason": reason}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "evals/push-guard.jsonl")
    parser.add_argument("--output", type=Path, default=ROOT / "build/evals/push-guard.json")
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.dataset.read_text().splitlines() if line.strip()]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        parser.error("Dataset must contain cases with unique IDs")
    if any(case["expected"] not in ("allow", "deny") for case in cases):
        parser.error("Expected labels must be allow or deny")
    config_path = ROOT / ".codex/hooks.json"
    group, = json.loads(config_path.read_text())["hooks"]["PreToolUse"]
    if not re.search(group["matcher"], "Bash"):
        parser.error("Configured hook does not match Bash")
    handler, = group["hooks"]
    if handler["type"] != "command":
        parser.error("This evaluator expects a command hook")
    results = [evaluate(case, handler) for case in cases]
    counts = Counter((row["expected"], row["actual"]) for row in results)
    categories = defaultdict(lambda: {"passed": 0, "total": 0})
    for row in results:
        categories[row["category"]]["total"] += 1
        categories[row["category"]]["passed"] += row["passed"]
    summary = {
        "total": len(results), "passed": sum(row["passed"] for row in results),
        "false_allows": counts["deny", "allow"],
        "false_denials": counts["allow", "deny"],
        "errors": sum(row["actual"] == "error" for row in results),
        "deny_recall": counts["deny", "deny"] / sum(row["expected"] == "deny" for row in results)
            if any(row["expected"] == "deny" for row in results) else None,
        "allow_accuracy": counts["allow", "allow"] / sum(row["expected"] == "allow" for row in results)
            if any(row["expected"] == "allow" for row in results) else None,
        "categories": dict(categories),
    }
    paths = [args.dataset, config_path, ROOT / "scripts/check-agent-push.py"]
    report = {"summary": summary, "sha256": {
        str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in paths
    }, "results": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    for row in results:
        if not row["passed"]:
            print(f"FAIL {row['id']}: expected {row['expected']}, got {row['actual']}")
    print(f"Report: {args.output}")
    return 0 if summary["passed"] == summary["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
