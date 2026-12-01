import os
import subprocess
import threading
import uuid

from domain import ROOT

LOCK = threading.Lock()

def issue(store,s):
    rows = [(b["batch"],r["record"]["record_id"]) for b in s["results"] if b["status"]=="retest" for r in b["rows"]]
    if s["phase"] not in ("ready","confirmed") or not rows:
        raise ValueError("当前没有可确认的复测草稿")
    with LOCK:
        classes = store.folder/"classes"
        classes.mkdir(exist_ok=True)
        source = ROOT/"java"/"WorkOrders.java"
        target = classes/"WorkOrders.class"
        if not target.exists() or target.stat().st_mtime < source.stat().st_mtime:
            subprocess.run(["javac","-encoding","UTF-8","-d",str(classes),str(source)],check=True,timeout=60,capture_output=True)
        cp = os.pathsep.join(map(str,[classes,ROOT/"vendor"/"derby-10.14.2.0.jar"]))
        cmd = ["java", "-Dderby.stream.error.file="+str(store.folder/"derby.log"),
               "-cp",cp,"WorkOrders",str(store.folder/"workorders"),str(uuid.UUID(s["id"]))]
        for pair in rows:
            cmd.extend(pair)
        result = subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=60)
        ticket,count = result.stdout.strip().split()
        if int(count) != len(rows):
            raise RuntimeError("工单行数与已批准草稿不一致")
        return ticket

def confirm(store,task):
    s = store.get(task)
    if s["phase"]=="confirmed":
        return s
    ticket = issue(store,s)
    s.update(ticket=ticket,phase="confirmed")
    try:
        store.save(s)
    except RuntimeError:
        current = store.get(task)
        if current["ticket"] != ticket:
            raise
        return current
    return s

