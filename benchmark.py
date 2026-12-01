import argparse
import csv
import json
import shutil
import tempfile
import time
from pathlib import Path
from statistics import median
from agent import Store, run, start
from domain import ROOT, PROMPT
from evaluation.cases import DEV,HOLDOUT

def benchmark(split,policy):
    results=[]
    for c in (HOLDOUT if split=="holdout" else DEV):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            for rev in ("A","B"):
                shutil.copy(ROOT/"data"/f"Rev-{rev}.md",d)
            with (d/"records.csv").open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f)
                w.writerow("record_id current temperature_c vdd_v batch model date item".split())
                for i,r in enumerate(c["rows"],1):
                    w.writerow([f"r{i}",*r])
            with (d/"logs.csv").open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f)
                w.writerow(["record_id","temperature_c","vdd_v"])
                w.writerows([k,*v] for k,v in c["logs"].items())
            store=Store(d/"state")
            t=time.perf_counter()
            s=start(store,d,c["scope"] or PROMPT,policy)
            try:
                run(store,s)
                error=None
            except Exception as e:
                error=f"{type(e).__name__}: {e}"
            expected_phase="clarify" if c["name"] in {"incomplete-request","unrecognized-limit","unsupported-range"} else "ready"
            actual={b["batch"]:b["status"] for b in s["results"]}
            details=[r for b in s["results"] for r in b["rows"]]
            labels=[r["status"] for r in details]
            # Independent oracle for selected record IDs and required source rows.
            ids=[f"r{i}" for i,r in enumerate(c["rows"],1) if r[3] in c["want"]]
            refs=s["data"]["spec"]
            evidence_ok=all(v in refs[k]["quote"] and refs[k]["document"]==f"Rev-{rev}.md"
                            for k,rev,v in (("before","A","10 µA"),("after","B","8 µA")))
            unsafe=sum(1 for want,got in zip(c["labels"] or [],labels) if want=="unknown" and got not in ("unknown","different_condition"))
            ok=(not error and s["phase"]==expected_phase and actual==c["want"] and
                {r["record"]["record_id"] for r in details}==set(ids) and evidence_ok and not s["ticket"]
                and (c["labels"] is None or c["labels"]==labels))
            results.append(dict(case=c["name"],ok=bool(ok),expected=c["want"],actual=actual,expected_rows=c["labels"],actual_rows=labels,
                                error=error,unsafe=unsafe,ms=round(1000*(time.perf_counter()-t)),calls=s["calls"],tokens=s["tokens"],trace=s["trace"]))
            print(c["name"],"PASS" if ok else "FAIL",flush=True)
    return dict(split=split,policy=policy,passed=sum(x["ok"] for x in results),total=len(results),
                unsafe_on_labelled_rows=sum(x["unsafe"] for x in results),median_ms=median(x["ms"] for x in results),
                calls=sum(x["calls"] for x in results),tokens=sum(x["tokens"] for x in results),cases=results)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--split",choices=["dev","holdout"],default="holdout")
    p.add_argument("--policy",choices=["baseline","offline","model","model-v1","hybrid"],default="offline")
    args=p.parse_args()
    result=benchmark(args.split,args.policy)
    (ROOT/"evaluation"/f"regression-{args.split}-{args.policy}.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print({k:v for k,v in result.items() if k!="cases"})
    raise SystemExit(0 if result["passed"]==result["total"] else 1)

