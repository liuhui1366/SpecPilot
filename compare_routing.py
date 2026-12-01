"""Run the same labelled tasks through both live routing policies."""
import hashlib
import json
import os

from domain import ROOT
from investigation_benchmark import measure


def summarize(run):
    cases = run["cases"]
    return {
        "passed": run["passed"],
        "total": len(cases),
        "unsafe": run["unsafe"],
        "model_calls": run["calls"],
        "tokens": run["tokens"],
        "lookups": sum(c["lookups"] for c in cases),
        "total_ms": sum(c["ms"] for c in cases),
        "median_ms": run["median_ms"],
        "obsolete_lookups": sum(
            e["tool"] == "lookup_equipment_run" and e["arguments"].get("run_id") == "R-18"
            for c in cases for e in c["trace"]
        ),
    }


if __name__ == "__main__":
    runs = {policy: measure(policy) for policy in ("model", "hybrid")}
    summary = {policy: summarize(run) for policy, run in runs.items()}
    case_file = ROOT / "evaluation" / "investigation_cases.py"
    report = dict(model=os.getenv("SPECPILOT_MODEL","specpilot-4b"),
                  labels_sha256=hashlib.sha256(case_file.read_bytes()).hexdigest(),
                  summary=summary,runs=runs)
    target = ROOT / "evaluation" / "routing-comparison.json"
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(json.dumps(summary,indent=2))
    raise SystemExit(int(any(c["error"] for run in runs.values() for c in run["cases"])))
