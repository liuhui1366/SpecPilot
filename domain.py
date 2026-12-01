"""Snapshot a versioned evidence set and adjudicate measurements deterministically."""
import csv
import hashlib
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from vendor.spec_diff import compare_specs, norm, quantity

ROOT = Path(__file__).resolve().parent
PROMPT = "检查 DEMO 从 Rev. A 到 Rev. B 上周的待机电流记录，需要复测的先给我看"
ITEM = "待机电流"
ANCHOR = date(2026, 11, 29)  # Clock of the bundled historical dataset.

def parse_request(message, anchor=ANCHOR):
    """Conservative local intent parser for the demo's bounded vocabulary."""
    compact = re.sub(r"[\s，。；、,;：:？?！!]", "", message)
    if "DEMO" not in compact or ITEM not in compact:
        return None
    if not re.search(r"Rev\.?A(?:升到|升级到|到|至|→|->)Rev\.?B", compact, re.I):
        return None
    if "上周" in compact:
        start = anchor - timedelta(days=anchor.weekday() + 7)
        end = start + timedelta(days=6)
        period = "上周"
    else:
        dates = re.search(r"(\d{4}-\d{2}-\d{2})(?:到|至|~)(\d{4}-\d{2}-\d{2})", compact)
        if not dates:
            return None
        try:
            start, end = map(date.fromisoformat, dates.groups())
        except ValueError:
            return None
        period = dates.group()
    batch_match = re.search(r"批次([A-Za-z0-9_-]+)", compact)
    # Reject unrecognized constraints instead of silently expanding the scope.
    rest = compact.replace(period, "", 1)
    if batch_match:
        rest = rest.replace(batch_match.group(), "", 1)
    rest = re.sub(r"Rev\.?A(?:升到|升级到|到|至|→|->)Rev\.?B", "", rest, count=1, flags=re.I)
    for token in ("需要补测的先给我看", "需要复测的先给我看", "列出受影响的批次", "测试记录",
                  ITEM, "DEMO", "的电气规范", "测试规范", "芯片", "检查", "分析", "核查", "请", "从", "的", "记录", "仅", "只看"):
        rest = rest.replace(token, "")
    if rest or start > end:
        return None
    return dict(model="DEMO", item=ITEM, start=str(start), end=str(end),
                batch=batch_match[1] if batch_match else None)

def read_csv(path, required, id_column="record_id"):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path.name} 缺少必要列")
        rows = list(reader)
    ids = [r[id_column] for r in rows]
    if any(not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError(f"{path.name} 记录编号必须非空且唯一")
    return rows

def snapshot(folder, mode):
    chunks = []
    for rev in ("A", "B"):
        name = f"Rev-{rev}.md"
        content = (folder / name).read_text(encoding="utf-8-sig")
        chunks.append([dict(content=content, item_name="DEMO", file_title=name, title="电气测试规范",
                            chunk_id=hashlib.sha256(content.encode()).hexdigest())])
    diff = compare_specs(*chunks)
    candidates = [r for r in diff["rows"] if any(
        entry and entry["parameter"] == ITEM for entry in (r["before"], r["after"]))]
    if len(candidates) != 1 or not all(candidates[0][k] for k in ("before","after")):
        raise ValueError("待机电流规格不唯一，请人工核对")
    spec = candidates[0]
    for entry in (spec["before"], spec["after"]):
        cond = re.fullmatch(r"适用条件=([+-]?[\d.]+)\s*°C,\s*VDD\s*=\s*([\d.]+)\s*V", norm(entry["condition"]))
        q = quantity(entry["value"], entry["unit"])
        if not cond or entry["limit"] != "上限" or not q or q[1:3] != ("A", ""):
            raise ValueError("当前引擎仅支持明确的电流上限、温度和 VDD")
        entry["required"] = dict(zip(("temperature_c", "vdd_v"), cond.groups()))
    if spec["before"]["required"] != spec["after"]["required"]:
        raise ValueError("两个版本的条件不同，请人工核对")
    record_source={"audit-match":"records-audit.csv","audit-conflict":"records-audit.csv",
                   "audit-pass":"records-audit-pass.csv"}.get(mode,"records.csv")
    records = read_csv(folder/record_source, set("record_id batch model item date current temperature_c vdd_v".split()))
    for r in records:
        if not r["batch"] or str(date.fromisoformat(r["date"])) != r["date"]:
            raise ValueError("批次或日期无效")
    log_source = {"linked":"logs-linked.csv","conflict":"logs-linked.csv","narrative":"logs-narrative.csv"}.get(mode,"logs.csv")
    if mode in ("audit-match","audit-conflict","audit-pass"):
        log_source="logs-linked.csv"
    equipment_source = "equipment-conflict.csv" if mode in ("conflict","audit-conflict") else "equipment.csv"
    logs = read_csv(folder/log_source, {"record_id","temperature_c","vdd_v"}) if mode!="missing" else []
    equipment_path = folder/equipment_source
    runs = read_csv(equipment_path, set("run_id device batch start end setpoint_c sensor_c".split()),"run_id") if equipment_path.exists() else []
    return dict(spec=spec, records=records, logs={r["record_id"]:r for r in logs},log_source=log_source,
                equipment={r["run_id"]:r for r in runs},equipment_source=equipment_source)

def select_records(data, scope):
    return [r for r in data["records"] if r["model"] == scope["model"] and r["item"] == scope["item"]
            and scope["start"] <= r["date"] <= scope["end"] and (not scope["batch"] or r["batch"] == scope["batch"])]

def judge(record, log, spec):
    facts = dict(record)
    used = []
    for key, expected in spec["after"]["required"].items():
        original, extra = facts[key], (log or {}).get(key)
        try:
            if original and extra and Decimal(original) != Decimal(extra):
                return "unknown", f"{key} 与原始日志冲突"
            if not original and extra:
                facts[key] = extra
                used.append(f"{key}={extra}")
            if not facts[key] or not Decimal(facts[key]).is_finite():
                return "unknown", f"缺少或无效的 {key}"
        except InvalidOperation:
            return "unknown", f"{key} 不是有效数值"
    for key, expected in spec["after"]["required"].items():
        if Decimal(facts[key]) != Decimal(expected):
            return "different_condition", f"{key}={facts[key]}，要求 {expected}"
    measured = quantity(facts["current"], "")
    if not measured or measured[1:3] != ("A", ""):
        return "unknown", "测量值或电流单位无法解析"
    old, new = [quantity(spec[k]["value"], spec[k]["unit"])[0] for k in ("before","after")]
    value = measured[0]
    result = ("pass" if value <= new else "new_fail") if value <= old else ("now_pass" if value <= new else "still_fail")
    return result, f"{value.scaleb(6):f} µA；旧版上限 {spec['before']['value']}，新版上限 {spec['after']['value']}" + ("；日志补证 "+", ".join(used) if used else "")

def report(state):
    records = select_records(state["data"], state["scope"])
    batches = defaultdict(list)
    for r in records:
        log = state["evidence"].get(r["record_id"])
        status, reason = judge(r, log, state["data"]["spec"])
        path=state.get("investigations",{}).get(r["record_id"],{})
        if path.get("block"):
            status,reason="unknown",path["block"]
        elif path.get("requires_sensor") and not any(e["kind"]=="sensor" for e in path["events"]):
            status,reason="unknown","新版超限待核验：尚未取得可关联的传感器实测温度"
        batches[r["batch"]].append(dict(record=r,status=status,reason=reason,log=log,chain=path.get("events",[])))
    results = []
    for batch, rows in sorted(batches.items()):
        codes = {r["status"] for r in rows}
        # A measurement at the required condition covers the batch. Uncertain
        # readings still need review; different-temperature readings alone do not suffice.
        status = ("review" if codes & {"new_fail","still_fail"} else "pending" if "unknown" in codes
                  else "retest" if codes == {"different_condition"} else "pass")
        results.append(dict(batch=batch, status=status, rows=rows))
    return results

