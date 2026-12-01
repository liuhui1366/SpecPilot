"""Turn free-form Chinese into an editable proposal for explicit user approval."""
import re
import json
import time
from datetime import date
from agent import complete
from domain import ANCHOR, parse_request

def propose(store,s):
    started=time.perf_counter()
    if s["phase"]!="clarify" or s["policy"] not in ("model","hybrid"):
        raise ValueError("仅真实模型的待澄清任务可生成范围草案")
    fields={key:{"type":"string","description":note} for key,note in {
        "start":"Inclusive ISO date or empty if unknown","end":"Inclusive ISO date or empty if unknown",
        "batch":"批次编号；未指定则为空","model":"原文中的芯片型号","item":"原文中的测试项",
        "before":"旧版本字母，例如 A","after":"新版本字母，例如 B",
        "extra":"仅提取用户明确提出但系统不能表达的额外筛选条件；用户没有提出额外筛选条件时填空字符串"}.items()}
    known=[name for name,pattern in [("型号 DEMO",r"\bDEMO"),("测试项 待机电流","待机电流"),
           ("旧版 A",r"Rev\.?\s*A"),("新版 B",r"Rev\.?\s*B"),("上周日期区间","上星期|上周")]
           if re.search(pattern,s["request"],re.I)]
    answer=complete(dict(max_tokens=320,messages=[
        dict(role="system",content=f"请用 propose_scope 工具提取原文的结构化字段。今天 {ANCHOR}（星期日），上星期或上周是 2026-11-16 至 2026-11-22。缺失字段填空字符串。用户原文已识别字段："+ "、".join(known)),
        dict(role="user",content=s["request"])],tool_choice="required",tools=[dict(type="function",function=dict(name="propose_scope",description="Draft a scope for human review",parameters=dict(type="object",properties=fields,required=list(fields),additionalProperties=False)))]))
    calls=answer["choices"][0]["message"].get("tool_calls") or []
    if len(calls)!=1 or calls[0]["function"]["name"]!="propose_scope":
        raise ValueError("模型未生成有效范围草案，请直接补全任务指令")
    args=json.loads(calls[0]["function"]["arguments"])
    if set(args)!=set(fields) or any(not isinstance(v,str) for v in args.values()):
        raise ValueError("范围草案字段无效，请直接补全任务指令")
    proposal=""
    unresolved=""
    revisions=[re.sub(r"^REV\.?\s*","",args[k].upper()).strip() for k in ("before","after")]
    if (args["model"].upper(),args["item"],*revisions)!=("DEMO","待机电流","A","B"):
        unresolved="请核对型号、测试项及两个版本。"
    if not args["start"] or not args["end"]:
        unresolved="请补充起止日期。"
    if not unresolved:
        start,end=[date.fromisoformat(args[k]) for k in ("start","end")]
        if args["batch"] and not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",args["batch"]):
            raise ValueError("批次格式无效")
        proposal=f"检查 DEMO 从 Rev. A 到 Rev. B {start}至{end} 的待机电流记录"
        if args["batch"]:
            proposal+=" 只看批次"+args["batch"]
        if not parse_request(proposal):
            raise ValueError("模型建议的范围无效")
    usage=answer.get("usage") or {}
    s["calls"]+=1
    s["tokens"]+=usage.get("total_tokens",0)
    s["proposal"]=dict(request=proposal,unresolved=unresolved,review_note=args["extra"].strip())
    s["trace"].append(dict(tool="propose_scope",arguments=args,result=s["proposal"],original_request=s["request"],usage=usage,
                           ms=round(1000*(time.perf_counter()-started))))
    store.save(s)
    return s

