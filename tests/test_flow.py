import csv
import shutil
import tempfile
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from agent import Store, advance, clarify, run, start
from domain import ROOT, PROMPT, parse_request
from orders import confirm, issue
from investigation import explicitly_void

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)
        self.data=self.path/"data"
        shutil.copytree(ROOT/"data",self.data)
        self.store=Store(self.path/"state")

    def create(self,**kwargs):
        return start(self.store,self.data,**kwargs)

    def test_snapshot_restart_and_exactly_once(self):
        s=self.create()
        advance(self.store,s)
        (self.data/"Rev-B.md").write_text("Rev. C",encoding="utf-8")
        (self.data/"logs.csv").write_text("record_id,temperature_c,vdd_v\n",encoding="utf8")
        reopened=Store(self.path/"state")
        s=run(reopened,reopened.get(s["id"]))
        self.assertEqual({b["batch"]:b["status"] for b in s["results"]},
                         {"A":"review","B":"pass","C":"review","D":"retest"})
        self.assertEqual(s["results"][2]["rows"][0]["log"]["temperature_c"],"25")
        self.assertFalse((reopened.folder/"workorders").exists())
        # Crash between durable Java commit and Python checkpoint.
        first=issue(reopened,s)
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls=list(pool.map(lambda _:confirm(reopened,s["id"])["ticket"],range(2)))
        self.assertEqual(calls,[first,first])
        self.assertEqual(confirm(reopened,s["id"])["ticket"],first)

    def test_missing_log_and_api_guard(self):
        s=self.create(logs="missing")
        with self.assertRaises(ValueError):
            confirm(self.store,s["id"])
        run(self.store,s)
        self.assertEqual(s["results"][2]["status"],"pending")
        self.assertIsNone(s["ticket"])

    def test_retry_and_loop_budget(self):
        s=self.create(policy="model",logs="linked")
        advance(self.store,s)
        advance(self.store,s)
        advance(self.store,s)
        with patch("investigation.choose_model",side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                advance(self.store,s)
        s=self.store.get(s["id"])
        self.assertEqual(s["phase"],"decide")
        with patch("investigation.choose_model",return_value=("R-17",{})):
            run(self.store,s)
        self.assertEqual(len(s["trace"]),5)
        self.assertEqual(s["trace"][-1]["tool"],"finish_review")
        self.assertEqual(s["calls"],1)

    def test_unknown_run_id_is_never_queried(self):
        s=self.create(policy="model",logs="linked")
        bad={"choices":[{"message":{"tool_calls":[{"function":{"name":"lookup_equipment_run","arguments":'{"run_id":"R-99"}'}}]}}]}
        with patch("agent.complete",return_value=bad):
            run(self.store,s)
        self.assertEqual(s["results"][2]["status"],"pending")
        self.assertFalse(any(x["tool"]=="lookup_equipment_run" for x in s["trace"]))

    def test_conflict_scene_uses_sensor_and_preserves_setpoint(self):
        s=run(self.store,self.create(logs="conflict"))
        row=s["results"][2]["rows"][0]
        self.assertEqual(row["status"],"different_condition")
        self.assertEqual(row["log"]["temperature_c"],"31")
        self.assertEqual([e["kind"] for e in row["chain"]],["raw","link","setpoint","sensor"])

    def test_budget_is_per_record_and_leaves_unresolved_cases_pending(self):
        (self.data/"logs.csv").write_text("record_id,temperature_c,vdd_v,note\nC01,,3.3,R-17 R-18 R-19\n",encoding="utf8")
        s=run(self.store,self.create(policy="baseline"))
        row=s["results"][2]["rows"][0]
        self.assertEqual(row["status"],"unknown")
        self.assertIn("上限",row["reason"])
        calls=[x for x in s["trace"] if x["tool"].startswith("lookup_") and x["arguments"]["record_id"]=="C01"]
        self.assertEqual(len(calls),3)

    def test_compare_and_swap(self):
        left=self.create()
        right=self.store.get(left["id"])
        advance(self.store,left)
        with self.assertRaises(RuntimeError):
            advance(self.store,right)
        self.assertEqual(len(self.store.get(left["id"])["trace"]),1)

    def test_clarify_and_no_empty_ticket(self):
        s=self.create(message="检查上周")
        self.assertEqual(s["phase"],"clarify")
        with self.assertRaises(ValueError):
            clarify(self.store,s,"查之前的")
        clarify(self.store,s,PROMPT+" 只看批次B")
        run(self.store,s)
        self.assertEqual(len(s["results"]),1)
        with self.assertRaises(ValueError):
            confirm(self.store,s["id"])

    def test_duplicate_record_is_rejected(self):
        with (self.data/"records.csv").open("a",encoding="utf8") as f:
            f.write("A01,A,DEMO,待机电流,2026-11-17,9 µA,25,3.3\n")
        with self.assertRaisesRegex(ValueError,"唯一"):
            self.create()

    def test_partial_write_rolls_back_and_changed_replay_rejected(self):
        s=run(self.store,self.create())
        batch=next(b for b in s["results"] if b["status"]=="retest")
        batch["rows"].append({"record":{"record_id":"X"*129}})
        with self.assertRaises(subprocess.CalledProcessError):
            issue(self.store,s)
        batch["rows"].pop()
        ticket=issue(self.store,s)
        batch["batch"]="changed-batch"
        with self.assertRaises(subprocess.CalledProcessError):
            issue(self.store,s)
        self.assertEqual(confirm(self.store,s["id"])["ticket"],ticket)

    def test_original_demo_request(self):
        s=parse_request("DEMO 芯片的电气规范从 Rev. A 升到 Rev. B。检查上周的待机电流记录，列出受影响的批次；需要补测的先给我看。")
        self.assertEqual((s["start"],s["end"]),("2026-11-16","2026-11-22"))

    def test_hybrid_structured_link_needs_no_model(self):
        with patch("agent.complete",side_effect=AssertionError("unexpected model request")):
            s=run(self.store,self.create(policy="hybrid",logs="linked"))
        self.assertEqual(s["calls"],0)
        row=s["results"][2]["rows"][0]
        self.assertEqual(row["status"],"new_fail")
        self.assertTrue(any(e["source"]=="结构化规则" for e in row["chain"]))

    def test_hybrid_rejects_model_choice_of_excluded_id(self):
        bad={"choices":[{"message":{"tool_calls":[{"function":{"name":"lookup_equipment_run","arguments":'{"run_id":"R-18"}'}}]}}]}
        with patch("agent.complete",return_value=bad) as model:
            s=run(self.store,self.create(policy="hybrid",logs="narrative"))
        schema=model.call_args.args[0]["tools"][0]["function"]["parameters"]
        self.assertEqual(schema["properties"]["run_id"]["enum"],["R-17"])
        self.assertEqual(s["results"][2]["status"],"pending")
        self.assertFalse(any(e["tool"]=="lookup_equipment_run" for e in s["trace"]))

    def test_hybrid_conflicting_structured_reference_requires_review(self):
        (self.data/"logs.csv").write_text("record_id,temperature_c,vdd_v,run_id,note\nC01,25,3.3,R-17,R-17 已撤销。\n",encoding="utf8")
        with patch("agent.complete",side_effect=AssertionError("unexpected model request")):
            s=run(self.store,self.create(policy="hybrid"))
        self.assertEqual(s["results"][2]["status"],"pending")
        self.assertIn("冲突",s["results"][2]["rows"][0]["reason"])

    def test_void_filter_requires_an_unambiguous_statement(self):
        self.assertEqual(explicitly_void("R-208 已撤销；实测见 R-209。"),{"R-208"})
        for text in ("R-18 已作废？","R-18 尚未作废。","R-18 已作废。R-18 仍在使用。",
                     "R-18 已作废。后已恢复。","若 R-18 已作废，请核对。"):
            with self.subTest(text=text):
                self.assertEqual(explicitly_void(text),set())

    def test_complete_condition_audit(self):
        for mode,status,count in [("audit-match","new_fail",2),("audit-conflict","unknown",2),("audit-pass","pass",0)]:
            with self.subTest(mode=mode), patch("agent.complete",side_effect=AssertionError("unexpected model call")):
                s=run(self.store,self.create(policy="hybrid",logs=mode))
                row=s["results"][0]["rows"][0]
                self.assertEqual(row["status"],status)
                self.assertEqual(sum(e["tool"].startswith("lookup_") for e in s["trace"]),count)
                self.assertEqual(any(e["kind"]=="risk" for e in row["chain"]),count>0)
                if mode=="audit-conflict":
                    self.assertTrue(any(e["kind"]=="conflict" for e in row["chain"]))
                    self.assertEqual(s["results"][0]["status"],"pending")
                self.assertIsNone(s["ticket"])

    def test_complete_new_fail_needs_actual_sensor_when_run_referenced(self):
        (self.data/"equipment.csv").write_text("run_id,device,batch,start,end,setpoint_c,sensor_c\nR-17,CH-02,C,2026-11-19T09:00:00,2026-11-19T10:00:00,25,\n",encoding="utf8")
        s=run(self.store,self.create(policy="hybrid",logs="audit-match"))
        row=s["results"][0]["rows"][0]
        self.assertEqual(row["status"],"unknown")
        self.assertIn("传感器",row["reason"])

