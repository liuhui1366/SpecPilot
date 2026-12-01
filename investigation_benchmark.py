"""Use the application entry points and independent record/evidence labels for all policies."""
import argparse
import csv
import json
import shutil
import tempfile
import time
from pathlib import Path
from statistics import mean, median

from agent import Store, start, run
from domain import ROOT, PROMPT
from evaluation.investigation_cases import CASES

def write_csv(path, template, overrides):
    with path.open("w",encoding="utf8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(template))
        writer.writeheader()
        if overrides is not None:
            writer.writerow({**template,**overrides})

def measure(policy):
    results=[]
    for name,raw,equipment,expected,kinds in CASES:
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            for filename in ("records.csv","Rev-A.md","Rev-B.md"):
                shutil.copy(ROOT/"data"/filename,folder)
            write_csv(folder/"logs.csv",dict(record_id="C01",temperature_c="",vdd_v="3.3",run_id="",note=""),raw)
            template=dict(run_id="R-17",device="CH-02",batch="C",status="active",
                start="2026-11-19T09:00:00",end="2026-11-19T10:00:00",setpoint_c="25",sensor_c="25")
            write_csv(folder/"equipment.csv",template,equipment)
            if raw and "R-18" in raw.get("note",""):
                with (folder/"equipment.csv").open("a",encoding="utf8",newline="") as f:
                    csv.DictWriter(f,fieldnames=list(template)).writerow({**template,"run_id":"R-18","status":"void","sensor_c":"85"})
            store=Store(folder/"state")
            t=time.perf_counter()
            s=start(store,folder,PROMPT+" 只看批次C",policy)
            error=None
            try:
                run(store,s)
            except Exception as exc:
                error=str(exc)
            ms=round(1000*(time.perf_counter()-t))
            rows=[r for b in s["results"] for r in b["rows"]]
            row=rows[0] if len(rows)==1 else {}
            events=row.get("chain",[])
            actual=row.get("status")
            expected_batch={"new_fail":"review","different_condition":"retest","unknown":"pending"}[expected]
            def has_evidence(kind):
                source="equipment.csv / R-17" if kind in {"setpoint","sensor","conflict","unlinked"} else None
                return any(e["kind"]==kind and e["record_id"]=="C01" and e["text"] and
                    (source is None or e["source"]==source) for e in events)
            ok=(not error and row.get("record",{}).get("record_id")=="C01" and actual==expected
                and s["results"][0]["status"]==expected_batch and all(has_evidence(k) for k in kinds) and not s["ticket"])
            lookups=sum(x["tool"] in ("lookup_raw_log","lookup_equipment_run") for x in s["trace"])
            results.append(dict(name=name,ok=bool(ok),expected=expected,actual=actual,required=kinds,
                unsafe=expected=="unknown" and actual in ("pass","new_fail","still_fail","now_pass","different_condition"),
                lookups=lookups,calls=s["calls"],tokens=s["tokens"],ms=ms,error=error,trace=s["trace"]))
            print(name,actual,ok,flush=True)
    good=[r for r in results if r["ok"]]
    return dict(policy=policy,passed=len(good),total=len(results),unsafe=sum(r["unsafe"] for r in results),
        mean_lookups_success=round(mean(r["lookups"] for r in good),2) if good else None,
        median_ms=median(r["ms"] for r in results),tokens=sum(r["tokens"] for r in results),
        calls=sum(r["calls"] for r in results),cases=results)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--policy",choices=["offline","baseline","model","hybrid"],required=True)
    result=measure(parser.parse_args().policy)
    (ROOT/"evaluation"/("investigation-"+result["policy"]+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print({k:v for k,v in result.items() if k!="cases"})

