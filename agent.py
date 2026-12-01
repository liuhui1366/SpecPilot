"""Persisted bounded agent. Only the controller can authorize side effects."""
import json
import os
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.request import Request, urlopen

from domain import PROMPT, parse_request, report, select_records, snapshot
from investigation import investigate

def complete(payload):
    url = os.getenv("SPECPILOT_MODEL_URL", "http://127.0.0.1:18184/v1/chat/completions")
    payload.update(model=os.getenv("SPECPILOT_MODEL","specpilot-4b"), temperature=0)
    headers = {"Content-Type":"application/json"}
    if os.getenv("SPECPILOT_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["SPECPILOT_API_KEY"]
    req = Request(url, json.dumps(payload).encode(), headers)
    with urlopen(req,timeout=120) as response:
        return json.load(response)

def model_action(observation):
    names = {"lookup_raw_log":"Fetch original logs for all measurements with missing test conditions.",
             "finish_review":"Finalize the report when no further evidence can be retrieved."}
    payload = dict(model=os.getenv("SPECPILOT_MODEL","specpilot-4b"), temperature=0, max_tokens=100,
                   messages=[dict(role="system", content="Choose one tool. If unsearched records lack temperature or voltage, look up their logs before finishing. Once a lookup was attempted or no records are missing data, finish. Do not invent evidence."),
                             dict(role="user",content=json.dumps(observation,ensure_ascii=False))],
                   tools=[dict(type="function",function=dict(name=k,description=v,parameters=dict(type="object",properties={},additionalProperties=False))) for k,v in names.items()],
                   tool_choice="required")
    answer = complete(payload)
    calls = answer["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1:
        raise ValueError("模型必须选择一个工具")
    call = calls[0]["function"]
    if call["name"] not in names or json.loads(call["arguments"]) != {}:
        raise ValueError("模型工具参数无效")
    return call["name"], answer.get("usage") or {}

class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True,exist_ok=True)
        self.db = self.folder/"tasks.sqlite"
        with self.connect() as con:
            con.execute("CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY, version INTEGER, state TEXT NOT NULL)")
    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.db,timeout=30)) as con, con:
            yield con
    def insert(self,s):
        with self.connect() as con:
            con.execute("INSERT INTO tasks VALUES(?,?,?)",(s["id"],0,json.dumps(s,ensure_ascii=False)))
    def get(self,task):
        with self.connect() as con:
            row = con.execute("SELECT state FROM tasks WHERE id=?",(task,)).fetchone()
        if not row:
            raise KeyError("任务不存在")
        return json.loads(row[0])
    def recent(self):
        with self.connect() as con:
            rows = con.execute("SELECT state FROM tasks ORDER BY rowid DESC LIMIT 30").fetchall()
        return [{k:s[k] for k in ("id","phase","request")} for (raw,) in rows for s in [json.loads(raw)]]
    def save(self,s):
        version = s["version"]
        s["version"] += 1
        with self.connect() as con:
            changed = con.execute("UPDATE tasks SET version=?,state=? WHERE id=? AND version=?",
                                  (s["version"],json.dumps(s,ensure_ascii=False),s["id"],version)).rowcount
        if not changed:
            raise RuntimeError("任务已被其他请求更新，请重新载入")

def start(store, folder, message=PROMPT, policy="offline", logs="available"):
    if policy not in ("offline","model","model-v1","baseline","hybrid") or logs not in ("available","missing","linked","conflict","narrative","audit-match","audit-conflict","audit-pass"):
        raise ValueError("无效的运行模式")
    if not isinstance(message,str) or not message.strip() or len(message)>2000:
        raise ValueError("请提供 1–2000 字的任务指令")
    scope = parse_request(message)
    s = dict(id=uuid.uuid4().hex,version=0,request=message,policy=policy,logs_mode=logs,scope=scope,
             phase="compare" if scope else "clarify",data=snapshot(folder,logs),
             evidence={},trace=[],results=[],tokens=0,calls=0,ticket=None)
    if policy!="model-v1":
        s["investigations"]={}
    store.insert(s)
    return s

def clarify(store,s,message):
    if s["phase"] != "clarify":
        raise ValueError("任务当前无需澄清")
    scope = parse_request(message)
    if not scope:
        raise ValueError("请补全型号、版本、日期范围、测试项；可附加批次")
    s.update(scope=scope,request=message,phase="compare")
    store.save(s)

def advance(store,s):
    """One checkpoint per tool. Model errors leave the previous checkpoint retryable."""
    phase = s["phase"]
    if phase not in ("compare","scan","decide"):
        return
    t = time.perf_counter()
    usage = {}
    if phase == "compare":
        tool, args, output = "compare_specs", ["Rev. A","Rev. B"], s["data"]["spec"]["status"]
        s["phase"] = "scan"
    elif phase == "scan":
        rows = select_records(s["data"],s["scope"])
        tool,args,output = "find_test_records",s["scope"],[r["record_id"] for r in rows]
        s["phase"] = "decide"
    elif "investigations" in s:
        tool,args,output,usage=investigate(s,complete)
    else:
        rows = select_records(s["data"],s["scope"])
        missing = [r["record_id"] for r in rows if not r["temperature_c"] or not r["vdd_v"]]
        searched = any(event["tool"]=="lookup_raw_log" for event in s["trace"])
        observation = dict(missing_conditions=missing,lookup_already_attempted=searched,
                           matches=len(rows),retrieved_logs=list(s["evidence"]))
        if s["policy"]=="model" and (searched or not missing):
            tool = "finish_review"
        elif s["policy"] in ("model","model-v1"):
            tool, usage = model_action(observation)
            s["calls"] += 1
            s["tokens"] += usage.get("total_tokens",0)
        else:
            tool = "lookup_raw_log" if not searched and (missing or s["policy"]=="baseline") else "finish_review"
        args = observation
        if tool == "lookup_raw_log" and not searched:
            ids = [r["record_id"] for r in rows] if s["policy"]=="baseline" else missing
            s["evidence"] = {i:s["data"]["logs"][i] for i in ids if i in s["data"]["logs"]}
            output = dict(queried=ids, found=list(s["evidence"]))
        else:
            output = "重复补查已截断" if tool=="lookup_raw_log" else "已生成影响清单"
            s["results"] = report(s)
            s["phase"] = "ready"
    s["trace"].append(dict(tool=tool,arguments=args,result=output,usage=usage,ms=round(1000*(time.perf_counter()-t))))
    store.save(s)

def run(store,s):
    while s["phase"] in ("compare","scan","decide"):
        advance(store,s)
    return s

