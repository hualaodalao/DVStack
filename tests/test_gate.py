import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from dvstack.flow import FlowError
from dvstack.flow.config import load_project
from dvstack.gate import run_gate
from dvstack.gate import settings as settings_mod

from flowutil import make_repo

TESTLIST = """dut: demo
tier: nightly
defaults: {configs: [cfg_example], seeds: 1}
tests:
  - test: demo_tp01_01_dir_01
    tp: TP-demo-01.01
"""

TESTPLAN = """dut: demo
version: 0.1
features:
  - id: F1
    name: f
    desc: d
    testpoints:
      - id: TP-demo-01.01
        desc: d
        priority: P0
        method: [dir, rand]
        cases: [demo_tp01_01_dir_01]
        coverage: [cg_demo_tp01_01.cp_addr]
        status: passing
      - id: TP-demo-01.02
        desc: d
        priority: P1
        method: [dir]
        cases: [demo_tp01_02_dir_01]
        coverage: []
        status: passing
      - id: TP-demo-01.03
        desc: d
        priority: P0
        method: [formal]
        cases: [demo_tp01_03_formal_01]
        coverage: []
        status: passing
"""

WAIVER = """tier: nightly
waivers:
  - id: W1
    gate: {gate}
    item: {item}
    reason: r
    owner: o
    approved_by: a
    expires: {expires}
"""


def job(test, tp, kind="pass", verdict="ok", expect="pass", config="cfg_example", seed=1):
    return {"dut": "demo", "test": test, "tp": tp, "config": config, "seed": seed,
            "kind": kind, "verdict": verdict, "expect": expect}


def regress_summary(run_id, sha, results, tier="nightly", started="2026-12-10T10:00:00"):
    return {
        "run_id": run_id, "dvstack_version": "0.1.0", "started_at": started,
        "finished_at": started, "duration_s": 1.0,
        "testlist": {"path": "regress/testlists/demo_smoke.yaml", "sha256": sha,
                     "dut": "demo", "tier": tier},
        "toolchain": {}, "jobs_parallel": 1,
        "counts": {"jobs": len(results), "ok": sum(r["verdict"] == "ok" for r in results),
                   "bad": sum(r["verdict"] != "ok" for r in results)},
        "clusters": [], "results": results, "run_dir": f"regress/results/{run_id}",
    }


def coverage_summary(run_id, *, code=None, functional=None, gaps=(), functional_ok=True,
                     started="2026-12-10T11:00:00"):
    code = code if code is not None else {
        "line": {"hit": 10, "total": 10, "pct": 100.0, "threshold": 90, "ok": True}}
    functional = functional if functional is not None else [
        {"tp": "TP-demo-01.01", "coverage": "cg_demo_tp01_01.cp_addr", "hit": 2, "total": 2,
         "pct": 100.0, "uncovered": []}]
    hit = sum(r["hit"] for r in functional)
    total = sum(r["total"] for r in functional)
    return {
        "run_id": run_id, "dvstack_version": "0.1.0", "started_at": started,
        "dut": "demo", "configs": ["cfg_example"], "scope": ["design"], "exclude": [],
        "settings": "coverage/demo.yaml", "sources": [], "merged_points": 10, "scoped_points": 10,
        "artifacts": {}, "code": code, "functional": functional,
        "functional_hit": hit, "functional_total": total,
        "functional_pct": round(100.0 * hit / total, 2) if total else 0.0,
        "functional_threshold": 100, "functional_ok": functional_ok,
        "gaps": list(gaps), "unregistered": [], "coverign": [],
        "uncovered_files": [], "uncovered_files_total": 0,
        "verdict": "pass", "run_dir": f"coverage/results/{run_id}",
    }


def formal_rec(case, status="proved", expect="proved", verdict="ok", explicit=False, depth=20):
    return {"dut": "demo", "case": case, "tp": "TP-demo-01.03", "config": "cfg_example",
            "mode": "prove", "depth": depth, "engine": "smtbmc", "multiclock": False,
            "timeout": 600, "expect": expect, "expect_explicit": explicit, "status": status,
            "verdict": verdict, "reason": "", "seconds": 1.0, "rc": 0, "sby_status": "PASS",
            "asserts": [], "assumes": [], "covers": [], "traces": [], "failed": [],
            "reached": [], "unreached": [], "sby": "", "harness": "", "log": "", "run_dir": ""}


def formal_summary(run_id, results, started="2026-12-10T12:00:00"):
    return {
        "run_id": run_id, "dvstack_version": "0.1.0", "started_at": started,
        "finished_at": started, "duration_s": 1.0, "dut": "demo", "config": "cfg_example",
        "top": "demo_dut", "settings": "formal/demo.yaml", "toolchain": {}, "jobs_parallel": 1,
        "counts": {"cases": len(results), "ok": sum(r["verdict"] == "ok" for r in results),
                   "bad": sum(r["verdict"] != "ok" for r in results)},
        "results": results, "run_dir": f"formal/results/{run_id}",
    }


class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="verilator")
        self.project = load_project(self.root)
        self.lines: list[str] = []
        self.write("testplan/demo_testplan.yaml", TESTPLAN)
        self.write("regress/testlists/demo_smoke.yaml", TESTLIST)
        self.sha = hashlib.sha256(TESTLIST.encode()).hexdigest()
        # 固定 testplan mtime，避免"run 早于 testplan"的陈旧告警随当前时间抖动。
        os.utime(self.root / "testplan" / "demo_testplan.yaml", (1767225600, 1767225600))

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def put(self, base: str, run_id: str, summary: dict) -> None:
        self.write(f"{base}/{run_id}/summary.json", json.dumps(summary))

    def green_regress(self, run_id="demo_smoke_20261210_aaaaaa", **kw):
        results = [job("demo_tp01_01_dir_01", "TP-demo-01.01"),
                   job("demo_tp01_02_dir_01", "TP-demo-01.02", kind="fail", expect="fail")]
        self.put("regress/results", run_id, regress_summary(run_id, self.sha, results, **kw))

    def green_coverage(self, run_id="demo_cov_20261210_bbbbbb", **kw):
        self.put("coverage/results", run_id, coverage_summary(run_id, **kw))

    def green_formal(self, run_id="demo_formal_20261210_cccccc", results=None, **kw):
        results = results if results is not None else [formal_rec("demo_tp01_03_formal_01")]
        self.put("formal/results", run_id, formal_summary(run_id, results, **kw))

    def gate(self, **kw):
        return run_gate(self.root, self.project, out=self.lines.append, **kw)

    def items(self, summary, gate):
        return {it["item"]: it for it in summary["gates"][gate]["items"]}


class GreenTest(GateBase):
    def test_all_gates_pass_and_artifacts_written(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal()
        s = self.gate()
        self.assertEqual(s["verdict"], "pass")
        self.assertEqual({k: v["status"] for k, v in s["gates"].items()},
                         {"regress": "pass", "coverage": "pass", "formal": "pass", "review": "pass"})
        self.assertEqual(s["warnings"], [])
        rd = self.root / s["run_dir"]
        self.assertTrue((rd / "summary.json").is_file())
        self.assertTrue((rd / "report.md").is_file())
        hist = (self.root / "signoff" / "results" / "history.jsonl").read_text().strip()
        self.assertEqual(json.loads(hist)["verdict"], "pass")

    def test_latest_run_is_selected_by_started_at(self):
        self.green_regress("demo_smoke_20261210_old", started="2026-12-09T10:00:00")
        self.green_regress("demo_smoke_20261210_new", started="2026-12-10T10:00:00")
        self.green_coverage()
        self.green_formal()
        s = self.gate()
        self.assertEqual(s["gates"]["regress"]["source"]["run_id"], "demo_smoke_20261210_new")

    def test_tier_from_settings_and_cli_override(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal()
        self.write("signoff/demo.yaml", "tier: smoke\n")
        s = self.gate()
        self.assertEqual(s["tier"], "smoke")
        self.assertEqual(s["gates"]["regress"]["status"], "fail")
        s = self.gate(tier="nightly")
        self.assertEqual(s["tier"], "nightly")
        self.assertEqual(s["verdict"], "pass")

    def test_list_only_writes_nothing(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal()
        s = self.gate(list_only=True)
        self.assertTrue(s["list_only"])
        self.assertFalse((self.root / "signoff" / "results").exists())

    def test_gates_subset_skips_disabled(self):
        self.green_regress()
        self.put("coverage/results", "demo_cov_20261210_bad",
                 coverage_summary("demo_cov_20261210_bad",
                                  code={"line": {"hit": 1, "total": 10, "pct": 10.0,
                                                 "threshold": 90, "ok": False}}))
        self.write("signoff/demo.yaml", "tier: nightly\ngates: [regress]\n")
        s = self.gate()
        self.assertEqual(s["verdict"], "pass")
        self.assertEqual(list(s["gates"]), ["regress"])
        self.assertEqual(s["gates_disabled"], ["coverage", "formal", "review"])


class RegressGateTest(GateBase):
    def test_missing_source_fails_and_is_not_waivable(self):
        self.green_coverage()
        self.green_formal()
        self.write("signoff/demo.yaml", WAIVER.format(gate="regress", item="regress:nightly",
                                                      expires="2099-01-01"))
        s = self.gate()
        self.assertEqual(s["gates"]["regress"]["status"], "fail")
        it = self.items(s, "regress")["regress:nightly"]
        self.assertEqual((it["kind"], it["waived"], it["waiver"]), ("source", False, None))

    def test_stale_testlist_fails_and_is_not_waivable(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal()
        self.write("regress/testlists/demo_smoke.yaml", TESTLIST + "# changed\n")
        item = "regress:regress/testlists/demo_smoke.yaml"
        self.write("signoff/demo.yaml", WAIVER.format(gate="regress", item=item,
                                                      expires="2099-01-01"))
        s = self.gate()
        self.assertEqual(s["gates"]["regress"]["status"], "fail")
        it = self.items(s, "regress")[item]
        self.assertEqual((it["kind"], it["waived"]), ("stale", False))
        self.assertTrue(s["gates"]["regress"]["source"]["stale"])

    def test_bad_job_and_uncovered_priority_testpoint(self):
        results = [job("demo_tp01_01_dir_01", "TP-demo-01.01", kind="fail", verdict="bad")]
        self.put("regress/results", "demo_smoke_20261210_aaaaaa",
                 regress_summary("demo_smoke_20261210_aaaaaa", self.sha, results))
        self.green_coverage()
        self.green_formal()
        s = self.gate()
        kinds = {}
        for it in s["gates"]["regress"]["items"]:
            kinds.setdefault(it["item"], []).append(it["kind"])
        self.assertEqual(sorted(kinds["TP-demo-01.01"]), ["bad_job", "tp_uncovered"])
        self.assertEqual(kinds["TP-demo-01.02"], ["tp_uncovered"])
        self.assertNotIn("TP-demo-01.03", kinds)  # 只含 formal 的 testpoint 归 formal 门禁

    def test_formal_only_testpoint_not_required_in_regress(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal()
        s = self.gate()
        self.assertNotIn("TP-demo-01.03", self.items(s, "regress"))

    def test_explicit_run_id_must_match_dut_and_tier(self):
        self.green_regress(tier="smoke")
        self.green_coverage()
        self.green_formal()
        with self.assertRaises(FlowError):
            self.gate(regress="demo_smoke_20261210_aaaaaa")
        with self.assertRaises(FlowError):
            self.gate(regress="nope")


class CoverageGateTest(GateBase):
    def test_code_functional_gap_and_partial_entry(self):
        self.green_regress()
        self.green_formal()
        self.put("coverage/results", "demo_cov_20261210_bbbbbb", coverage_summary(
            "demo_cov_20261210_bbbbbb",
            code={"line": {"hit": 1, "total": 10, "pct": 10.0, "threshold": 90, "ok": False}},
            functional=[{"tp": "TP-demo-01.01", "coverage": "cg_demo_tp01_01.cp_addr",
                         "hit": 1, "total": 2, "pct": 50.0,
                         "uncovered": ["cp_addr.x @ tb/demo/env/demo_pkg.sv:1"]}],
            gaps=[{"tp": "TP-demo-01.01", "coverage": "cg_demo_tp01_01.cp_rdata_match",
                   "reason": "dat 里没有对应点"}],
            functional_ok=False))
        s = self.gate()
        got = self.items(s, "coverage")
        self.assertEqual(set(got), {"code:line", "functional",
                                    "gap:cg_demo_tp01_01.cp_rdata_match",
                                    "cg_demo_tp01_01.cp_addr"})
        self.assertEqual(s["gates"]["coverage"]["status"], "fail")

    def test_missing_source_fails(self):
        self.green_regress()
        self.green_formal()
        s = self.gate()
        self.assertEqual(self.items(s, "coverage")["coverage"]["kind"], "source")

    def test_p2_entry_not_required_to_be_fully_hit(self):
        self.write("testplan/demo_testplan.yaml",
                   TESTPLAN.replace("priority: P0\n        method: [dir, rand]",
                                    "priority: P2\n        method: [dir, rand]"))
        self.green_regress()
        self.green_formal()
        self.put("coverage/results", "demo_cov_20261210_bbbbbb", coverage_summary(
            "demo_cov_20261210_bbbbbb",
            functional=[{"tp": "TP-demo-01.01", "coverage": "cg_demo_tp01_01.cp_addr",
                         "hit": 1, "total": 2, "pct": 50.0, "uncovered": ["cp_addr.x @ f:1"]}],
            functional_ok=True))
        s = self.gate()
        self.assertEqual(s["gates"]["coverage"]["items"], [])
        self.assertEqual(s["gates"]["coverage"]["status"], "pass")


class FormalGateTest(GateBase):
    def test_missing_case_bad_case_and_undeclared_bounded_pass(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal(results=[
            formal_rec("demo_tp01_03_formal_01", status="bounded_pass", expect="bounded_pass"),
            formal_rec("demo_tp01_04_formal_01", status="cex", expect="proved", verdict="bad")])
        self.write("testplan/demo_testplan.yaml", TESTPLAN + """      - id: TP-demo-01.04
        desc: d
        priority: P1
        method: [formal]
        cases: [demo_tp01_04_formal_01, demo_tp01_05_formal_01]
        coverage: []
        status: passing
""")
        s = self.gate()
        got = self.items(s, "formal")
        self.assertEqual(got["demo_tp01_03_formal_01"]["kind"], "formal_undeclared")
        self.assertEqual(got["demo_tp01_04_formal_01"]["kind"], "formal_case")
        self.assertEqual(got["demo_tp01_05_formal_01"]["kind"], "formal_missing")

    def test_explicit_bounded_pass_needs_no_waiver(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal(results=[formal_rec("demo_tp01_03_formal_01", status="bounded_pass",
                                              expect="bounded_pass", explicit=True)])
        s = self.gate()
        self.assertEqual(s["gates"]["formal"]["status"], "pass")

    def test_na_without_formal_testpoints(self):
        self.write("testplan/demo_testplan.yaml", TESTPLAN.split("      - id: TP-demo-01.03")[0])
        self.green_regress()
        self.green_coverage()
        s = self.gate()
        self.assertEqual(s["gates"]["formal"]["status"], "na")
        self.assertEqual(s["verdict"], "pass")

    def test_missing_source_fails(self):
        self.green_regress()
        self.green_coverage()
        s = self.gate()
        self.assertEqual(self.items(s, "formal")["formal"]["kind"], "source")

    def test_run_older_than_testplan_warns(self):
        self.green_regress()
        self.green_coverage()
        self.green_formal(started="2026-12-01T12:00:00")
        tp = self.root / "testplan" / "demo_testplan.yaml"
        os.utime(tp, (1900000000, 1900000000))
        s = self.gate()
        self.assertEqual(s["verdict"], "pass")
        self.assertTrue(any("早于 testplan" in w for w in s["warnings"]))


class ReviewGateTest(GateBase):
    def test_draft_and_unknown_status_block(self):
        self.write("testplan/demo_testplan.yaml",
                   TESTPLAN.replace("status: passing", "status: draft", 1)
                            .replace("status: passing", "status: bogus", 1))
        self.green_regress()
        self.green_coverage()
        self.green_formal()
        s = self.gate()
        got = self.items(s, "review")
        self.assertEqual(set(got), {"TP-demo-01.01", "TP-demo-01.02"})
        self.assertIn("draft", got["TP-demo-01.01"]["detail"])
        self.assertIn("bogus", got["TP-demo-01.02"]["detail"])
        self.assertEqual(s["verdict"], "fail")

    def test_missing_testplan_is_an_error(self):
        (self.root / "testplan" / "demo_testplan.yaml").unlink()
        with self.assertRaises(FlowError):
            self.gate()


class WaiverTest(GateBase):
    def setUp(self):
        super().setUp()
        self.green_regress()
        self.green_coverage()
        self.green_formal()

    def test_waiver_makes_gate_waived(self):
        self.write("signoff/demo.yaml", WAIVER.format(gate="review", item="TP-demo-01.01",
                                                      expires="2099-01-01"))
        self.write("testplan/demo_testplan.yaml",
                   TESTPLAN.replace("status: passing", "status: draft", 1))
        s = self.gate()
        self.assertEqual(s["gates"]["review"]["status"], "waived")
        self.assertEqual(s["verdict"], "pass")
        self.assertEqual(self.items(s, "review")["TP-demo-01.01"]["waiver"], "W1")
        self.assertEqual([w["used"] for w in s["waivers"]], [True])

    def test_expired_waiver_blocks(self):
        self.write("signoff/demo.yaml", WAIVER.format(gate="review", item="TP-demo-01.01",
                                                      expires="2020-01-01"))
        self.write("testplan/demo_testplan.yaml",
                   TESTPLAN.replace("status: passing", "status: draft", 1))
        s = self.gate()
        it = self.items(s, "review")["TP-demo-01.01"]
        self.assertEqual((it["waived"], it["waiver_expired"]), (False, True))
        self.assertEqual(s["verdict"], "fail")
        self.assertTrue(any("过期" in w for w in s["warnings"]))

    def test_unused_waiver_warns(self):
        self.write("signoff/demo.yaml", WAIVER.format(gate="review", item="TP-demo-99.99",
                                                      expires="2099-01-01"))
        s = self.gate()
        self.assertEqual(s["verdict"], "pass")
        self.assertTrue(any("僵尸 waiver" in w for w in s["warnings"]))
        self.assertEqual([w["used"] for w in s["waivers"]], [False])


class SettingsTest(GateBase):
    def load(self, text):
        self.write("signoff/demo.yaml", text)
        return settings_mod.load_settings(self.root, "demo")

    def test_defaults_when_missing(self):
        cfg = settings_mod.load_settings(self.root, "demo")
        self.assertEqual((cfg["path"], cfg["tier"], cfg["gates"], cfg["waivers"]),
                         (None, "nightly", list(settings_mod.GATES), []))

    def test_waiver_optional_ticket_and_date_object(self):
        cfg = self.load("waivers:\n"
                        "  - id: W1\n    gate: formal\n    item: c\n    reason: r\n"
                        "    owner: o\n    approved_by: a\n    expires: 2099-01-01\n"
                        "    ticket: T-1\n")
        self.assertEqual(cfg["waivers"][0]["expires"], "2099-01-01")
        self.assertEqual(cfg["waivers"][0]["ticket"], "T-1")

    def test_rejects_bad_settings(self):
        cases = [
            "bogus: 1\n",
            "tier: hourly\n",
            "gates: [regress, nope]\n",
            "gates: []\n",
            "waivers: [{id: W1, gate: regress, item: i, reason: r, owner: o, approved_by: a}]\n",
            "waivers: [{id: W1, gate: regress, item: i, reason: r, owner: o, approved_by: a,"
            " expires: soon}]\n",
            "waivers: [{id: W1, gate: bogus, item: i, reason: r, owner: o, approved_by: a,"
            " expires: 2099-01-01}]\n",
            "waivers: [{id: W1, gate: regress, item: i, reason: r, owner: o, approved_by: a,"
            " expires: 2099-01-01, extra: 1}]\n",
            "waivers: [{id: W1, gate: regress, item: i, reason: r, owner: o, approved_by: a,"
            " expires: 2099-01-01}, {id: W1, gate: formal, item: j, reason: r, owner: o,"
            " approved_by: a, expires: 2099-01-01}]\n",
        ]
        for text in cases:
            with self.subTest(text=text):
                with self.assertRaises(FlowError):
                    self.load(text)


if __name__ == "__main__":
    unittest.main()
