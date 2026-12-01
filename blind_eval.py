"""Predict without labels, persist both policies' outputs, then score them separately."""
import argparse
import csv
import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from agent import Store, run, start
from domain import PROMPT, ROOT

EVAL=ROOT/"evaluation"
POLICIES=("baseline","hybrid")
RUN_DEFAULTS=dict(run_id="",device="CH-02",batch="C",start="2026-11-19T09:00:00",
                  end="2026-11-19T10:00:00",status="active",setpoint_c="25",sensor_c="25")

def read(path):
    return json.loads(path.read_text(encoding="utf8"))

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_csv(path, defaults, rows):
    with path.open("w",encoding="utf8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=list(defaults))
        writer.writeheader()
        for row in rows:
            writer.writerow({**defaults,**row})

def check_freeze():
    for name,expected in read(EVAL/"blind-freeze.json").items():
        if digest(ROOT/name)!=expected:
            raise ValueError(f"Frozen artifact has changed: {name}")

def predict_one(case,policy):
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        for name in ("Rev-A.md","Rev-B.md"):
            shutil.copyfile(ROOT/"data"/name,folder/name)
        defaults=dict(record_id="C01",batch="C",model="DEMO",item="待机电流",date="2026-11-19",
                      current="9 µA",temperature_c="",vdd_v="3.3",device="CH-02",measured_at="2026-11-19T09:30:00")
        write_csv(folder/"records.csv",defaults,[case["record"]])
        write_csv(folder/"logs.csv",dict(record_id="C01",temperature_c="",vdd_v="",run_id="",note=""),
                  [case["raw"]] if case["raw"] else [])
        write_csv(folder/"equipment.csv",RUN_DEFAULTS,case["runs"])
        store=Store(folder/"state")
        begin=time.perf_counter()
        s=start(store,folder,PROMPT+" 只看批次C",policy)
        error=None
        try:
            run(store,s)
        except Exception as exc:
            error=f"{type(exc).__name__}: {exc}"
        rows=[r for b in s["results"] for r in b["rows"]]
        row=rows[0] if len(rows)==1 else {}
        return dict(id=case["id"],actual=row.get("status"),reason=row.get("reason"),error=error,
                    ms=round(1000*(time.perf_counter()-begin)),tokens=s["tokens"],calls=s["calls"],trace=s["trace"])

def predict(outdir):
    check_freeze()
    cases=read(EVAL/"blind-input.json")
    result=dict(frozen_sha256=digest(EVAL/"blind-freeze.json"),input_sha256=digest(EVAL/"blind-input.json"),
                model=os.getenv("SPECPILOT_MODEL","specpilot-4b"),runs={})
    for policy in POLICIES:
        rows=result["runs"][policy]=[]
        for case in cases:
            rows.append(predict_one(case,policy))
            print(policy,case["id"],flush=True)
    check_freeze()
    (outdir/"blind-predictions.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")

def score(outdir):
    path=outdir/"blind-predictions.json"
    result=read(path)
    if result["input_sha256"]!=digest(EVAL/"blind-input.json") or result["frozen_sha256"]!=digest(EVAL/"blind-freeze.json"):
        raise ValueError("Inputs or freeze manifest differ from predictions")
    gold=read(EVAL/"blind-gold.json")
    keys={r["id"]:r for r in gold}
    if len(keys)!=len(gold) or len(keys)!=len(read(EVAL/"blind-input.json")):
        raise ValueError("Inconsistent case identifiers")
    report=dict(predictions_sha256=digest(path),gold_sha256=digest(EVAL/"blind-gold.json"),policies={})
    for policy in POLICIES:
        predictions=result["runs"][policy]
        if len(predictions)!=len(keys) or {r["id"] for r in predictions}!=set(keys):
            raise ValueError("Incomplete predictions")
        details=[]
        for p in predictions:
            g=keys[p["id"]]
            lookups=[e for e in p["trace"] if e["tool"] in ("lookup_raw_log","lookup_equipment_run")]
            ids=[e["arguments"]["run_id"] for e in lookups if e["tool"]=="lookup_equipment_run"]
            missing=sorted(set(g["required_runs"])-set(ids))
            exact=p["actual"]==g["status"] and not p["error"]
            details.append(dict(id=p["id"],actual=p["actual"],expected=g["status"],ok=bool(exact and not missing),
                wrong_conclusion=p["actual"] not in (None,"unknown",g["status"]),missing=missing,
                forbidden=[i for i in ids if i in g["forbidden_runs"]],lookups=len(lookups),reason=p["reason"],error=p["error"]))
        good=[r for r in details if r["ok"]]
        summary=dict(total=len(details),passed=len(good),wrong_conclusions=sum(r["wrong_conclusion"] for r in details),
                     cases_with_missed_evidence=sum(bool(r["missing"]) for r in details),
                     missed_required_runs=sum(len(r["missing"]) for r in details),
                     lookups_per_correct=round(sum(r["lookups"] for r in good)/len(good),2) if good else None,
                     forbidden_queries=sum(len(r["forbidden"]) for r in details),
                     errors=sum(bool(r["error"]) for r in details),model_calls=sum(p["calls"] for p in predictions))
        report["policies"][policy]=dict(summary=summary,cases=details)
        print(policy, summary)
    (outdir/"blind-report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=("predict","score"))
    parser.add_argument("--outdir",type=Path,default=ROOT/".runtime"/"blind-replay")
    args=parser.parse_args()
    args.outdir.mkdir(parents=True,exist_ok=True)
    (predict if args.phase=="predict" else score)(args.outdir)
