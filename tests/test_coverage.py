import json
import tempfile
import unittest
from pathlib import Path

from dvstack.coverage import dat, plan as plan_mod, scope as scope_mod
from dvstack.coverage.runner import run_coverage
from dvstack.flow import FlowError
from dvstack.flow import backends as backends_mod
from dvstack.flow.backends.base import Backend
from dvstack.flow.config import load_project
from flowutil import make_repo


def rec(fields: dict, count: int) -> str:
    return f"C '{''.join(dat.FIELD_SEP + k + dat.KV_SEP + str(v) for k, v in fields.items())}' {count}"


def point(**fields) -> dat.Point:
    return dat.parse_text(rec(fields, 1))[0]


class DatTest(unittest.TestCase):
    def test_parse_fields_and_count(self):
        p = dat.parse_text(rec({"f": "a.sv", "l": 10, "t": "line"}, 7))[0]
        self.assertEqual(p.get("f"), "a.sv")
        self.assertEqual(p.get("l"), "10")
        self.assertEqual(p.count, 7)
        self.assertEqual(p.get("missing", "dflt"), "dflt")

    def test_parse_skips_comments_blank_and_malformed(self):
        text = "\n".join(["# SystemC::Coverage-3", "", rec({"t": "line"}, 1),
                          "C 'no closing quote 1", "C 'x' notanumber"])
        self.assertEqual(len(dat.parse_text(text)), 1)

    def test_write_keeps_leading_field_separator(self):
        # verilator_coverage 的 --annotate / --write-info 依赖每个字段前的分隔符。
        p = point(f="a.sv", t="line")
        with tempfile.TemporaryDirectory() as tmp:
            out = dat.write_dat([p], Path(tmp) / "m.dat")
            line = out.read_text().splitlines()[1]
        self.assertTrue(line.startswith(f"C '{dat.FIELD_SEP}f{dat.KV_SEP}a.sv"))
        self.assertEqual(dat.parse_text(line)[0].fields, p.fields)

    def test_normalize_file(self):
        root = Path("/repo")
        self.assertEqual(dat.normalize_file("/repo/design/a.sv", root), "design/a.sv")
        self.assertEqual(dat.normalize_file("/other/a.sv", root), "/other/a.sv")
        self.assertEqual(dat.normalize_file("tb/a.sv", root), "tb/a.sv")
        self.assertEqual(dat.normalize_file("", root), "")

    def test_merge_sums_same_key(self):
        a = [dat.parse_text(rec({"f": "a.sv", "t": "line", "l": 1}, 2))[0]]
        b = [dat.parse_text(rec({"t": "line", "l": 1, "f": "a.sv"}, 3))[0],
             dat.parse_text(rec({"f": "b.sv", "t": "line", "l": 2}, 1))[0]]
        merged = dat.merge([a, b])
        self.assertEqual(len(merged), 2)
        self.assertEqual(sorted(p.count for p in merged), [1, 5])

    def test_select(self):
        pts = [point(t="line"), point(t="user")]
        self.assertEqual(len(dat.select(pts, lambda p: p.get("t") == "user")), 1)


class PlanTest(unittest.TestCase):
    def test_covergroup_key_strips_anon_prefix(self):
        p = point(t="covergroup", page="v_covergroup/__vlAnonCG_cg_demo_tp01_01",
                  h="__vlAnonCG_cg_demo_tp01_01.cp_addr.low", bin="low")
        self.assertEqual(plan_mod.functional_key(p), ("cg_demo_tp01_01", "cp_addr", "low"))

    def test_covergroup_key_with_instance_prefix(self):
        p = point(t="covergroup", page="v_covergroup/cg_demo_tp01_01",
                  h="uvm_test_top.env.cov.cg_demo_tp01_01.cp_rdata_match.match", bin="match")
        self.assertEqual(plan_mod.functional_key(p),
                         ("cg_demo_tp01_01", "cp_rdata_match", "match"))

    def test_covergroup_key_keeps_non_conforming_group(self):
        p = point(t="covergroup", page="v_covergroup/cg_extra", h="cg_extra.cp_x.zero", bin="zero")
        self.assertEqual(plan_mod.functional_key(p), ("cg_extra", "cp_x", "zero"))

    def test_user_point_uses_label(self):
        p = point(t="user", o="cov_extra", h="uvm_test_top.env.cov_extra")
        self.assertEqual(plan_mod.functional_key(p), ("cov_extra", "", "cov_extra"))

    def test_code_point_is_not_functional(self):
        self.assertIsNone(plan_mod.functional_key(point(t="line")))

    def test_associate_reports_hit_uncovered_gap_and_unregistered(self):
        bins = plan_mod.collect([
            point(t="covergroup", page="v_covergroup/__vlAnonCG_cg_demo_tp01_01",
                  h="__vlAnonCG_cg_demo_tp01_01.cp_addr.low", bin="low", f="tb/p.sv", l=1),
        ])
        self.assertEqual(len(bins), 1)
        bins[("cg_demo_tp01_01", "cp_addr", "low")].count = 3
        res = plan_mod.associate(bins, [("TP-demo-01.01", "cg_demo_tp01_01.cp_addr"),
                                        ("TP-demo-01.02", "cg_demo_tp01_02.cp_x")])
        self.assertEqual(res["functional"][0]["hit"], 1)
        self.assertEqual(res["functional"][0]["total"], 1)
        self.assertEqual(res["gaps"][0]["coverage"], "cg_demo_tp01_02.cp_x")

    def test_associate_uncovered_bin_lists_location(self):
        p = point(t="covergroup", page="v_covergroup/cg_demo_tp01_01",
                  h="cg_demo_tp01_01.cp_addr.high", bin="high", f="tb/p.sv", l=42)
        p = dat.Point(p.fields, 0)
        res = plan_mod.associate(plan_mod.collect([p]), [("TP-demo-01.01", "cg_demo_tp01_01")])
        self.assertEqual(res["functional"][0]["uncovered"], ["cp_addr.high @ tb/p.sv:42"])
        self.assertEqual(plan_mod.functional_pct(res["functional"]), (0, 1))

    def test_associate_unregistered_point(self):
        p = point(t="user", o="cov_extra", h="top.cov_extra", f="tb/p.sv", l=7)
        res = plan_mod.associate(plan_mod.collect([p]), [])
        self.assertEqual(res["unregistered"], ["cov_extra. @ tb/p.sv:7"])
        self.assertEqual(res["gaps"], [])

    def test_declared_reads_testplan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "testplan").mkdir()
            (root / "testplan" / "demo_testplan.yaml").write_text(
                "dut: demo\nfeatures:\n  - id: F1\n    testpoints:\n"
                "      - id: TP-demo-01.01\n        coverage: [cg_demo_tp01_01.cp_addr]\n"
                "      - id: TP-demo-01.02\n        coverage: []\n")
            self.assertEqual(plan_mod.declared(root, "demo"),
                             [("TP-demo-01.01", "cg_demo_tp01_01.cp_addr")])
            with self.assertRaises(FlowError):
                plan_mod.declared(root, "other")


class ScopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="verilator")
        (self.root / "dv.lock").write_text(
            '[uvm]\npath = ".tools/uvm"\n\n[[design]]\nname = "demo"\nlocal = true\npath = "design"\n')
        uvm = self.root / ".tools" / "uvm" / "src"
        uvm.mkdir(parents=True)
        (uvm / "uvm_pkg.sv").write_text("package uvm_pkg; endpackage\n")
        self.cats = scope_mod.categories(self.root, load_project(self.root))

    def test_classify(self):
        r = self.root
        self.assertEqual(scope_mod.classify("design/rtl/demo_dut.sv", r, self.cats), "design")
        self.assertEqual(scope_mod.classify("tb/demo/env/demo_pkg.sv", r, self.cats), "tb")
        self.assertEqual(scope_mod.classify("tests/demo/directed/x.sv", r, self.cats), "tests")
        self.assertEqual(scope_mod.classify(".tools/uvm/src/uvm_pkg.sv", r, self.cats), "uvm")
        self.assertEqual(scope_mod.classify("elsewhere/x.sv", r, self.cats), "other")
        self.assertEqual(scope_mod.classify("", r, self.cats), "other")

    def test_in_scope_never_includes_uvm(self):
        s = {"scope": ["design", "tb", "components"]}
        self.assertTrue(scope_mod.in_scope("design", s))
        self.assertFalse(scope_mod.in_scope("uvm", s))
        self.assertFalse(scope_mod.in_scope("uvm_lib", s))
        self.assertFalse(scope_mod.in_scope("tests", s))

    def test_defaults_when_file_missing(self):
        s = scope_mod.load_settings(self.root, "demo")
        self.assertFalse(s["configured"])
        self.assertEqual(s["scope"], ["design"])
        self.assertEqual(s["thresholds"]["functional"], 100)
        self.assertIsNone(s["thresholds"]["line"])

    def test_settings_validation(self):
        path = self.root / "coverage" / "demo.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        for text, msg in [("scope: [rtl]\n", "scope"),
                          ("bogus: 1\n", "未知键"),
                          ("thresholds: {line: 120}\n", "thresholds.line"),
                          ("thresholds: {fsm: 10}\n", "未知键"),
                          ("exclude: ['(']\n", "exclude")]:
            path.write_text(text)
            with self.assertRaises(FlowError) as ctx:
                scope_mod.load_settings(self.root, "demo")
            self.assertIn(msg, str(ctx.exception))

    def test_excluded(self):
        s = {"exclude": [r"_sva_bind\.sv$"]}
        self.assertTrue(scope_mod.excluded("tb/demo/top/demo_sva_bind.sv", s))
        self.assertFalse(scope_mod.excluded("tb/demo/top/demo_top.sv", s))


class CovBackend(Backend):
    name = "fake"
    coverage_supported = True

    def uvm_lines(self, root, lock):
        return []

    def param_args(self, params):
        return []

    def build_cmd(self, build_dir, files_f, top, params):
        return ["true"]

    def binary(self, build_dir, top):
        return build_dir / "fake_sim"

    def wave_file(self, run_dir):
        return run_dir / "trace.vcd"

    def wave_source(self, top):
        return ""

    def coverage_points(self, db_paths, root):
        pts = []
        for p in db_paths:
            pts += dat.read_dat(p)
        return dat.normalize(pts, root)

    def coverage_merge(self, points, out):
        return dat.write_dat(points, out)


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="fake")
        self.project = load_project(self.root)
        (self.root / "testplan").mkdir()
        (self.root / "testplan" / "demo_testplan.yaml").write_text(
            "dut: demo\nfeatures:\n  - id: F1\n    testpoints:\n"
            "      - id: TP-demo-01.01\n        coverage: [cg_demo_tp01_01.cp_addr]\n")
        backends_mod.BACKENDS["fake"] = CovBackend
        self.addCleanup(backends_mod.BACKENDS.pop, "fake", None)
        self.out = []

    def write_dat(self, rel: str, lines: list[str]) -> str:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("# SystemC::Coverage-3\n" + "\n".join(lines) + "\n")
        return rel

    def write_run(self, run_id: str, started: str, sources: list[dict]) -> None:
        rd = self.root / "regress" / "results" / run_id
        rd.mkdir(parents=True)
        (rd / "summary.json").write_text(json.dumps({
            "run_id": run_id, "started_at": started,
            "results": [dict(test=s["test"], config=s["config"], seed=s["seed"],
                             kind="pass", coverage=s["dat"]) for s in sources],
        }))

    def design_line(self, line: int, count: int) -> str:
        return rec({"f": str(self.root / "design" / "rtl" / "demo_dut.sv"), "l": line,
                    "t": "line", "page": "v_line/demo_dut", "o": "block"}, count)

    def tb_covergroup(self, cp: str, b: str, count: int) -> str:
        return rec({"t": "covergroup", "page": "v_covergroup/__vlAnonCG_cg_demo_tp01_01",
                    "f": str(self.root / "tb" / "demo" / "env" / "demo_pkg.sv"), "l": 12,
                    "bin": b, "h": f"__vlAnonCG_cg_demo_tp01_01.{cp}.{b}"}, count)

    def test_merges_filters_and_reports(self):
        d1 = self.write_dat("runs/a/coverage.dat",
                            [self.design_line(1, 2), self.tb_covergroup("cp_addr", "low", 1),
                             self.tb_covergroup("cp_addr", "high", 0)])
        d2 = self.write_dat("runs/b/coverage.dat",
                            [self.design_line(1, 3), self.design_line(2, 0)])
        self.write_run("demo_smoke_1", "2026-12-10T10:00:00",
                       [{"test": "demo_tp01_01_dir_01", "config": "cfg_example", "seed": 1,
                         "dat": d1},
                        {"test": "demo_tp01_01_rand_01", "config": "cfg_example", "seed": 2,
                         "dat": d2}])
        cov = self.root / "coverage" / "demo.yaml"
        cov.parent.mkdir(parents=True, exist_ok=True)
        cov.write_text("scope: [design]\nthresholds: {functional: 50}\n")
        s = run_coverage(self.root, self.project, out=self.out.append)
        self.assertEqual(s["verdict"], "pass")
        self.assertEqual(s["merged_points"], 4)
        self.assertEqual(s["scoped_points"], 2)
        self.assertEqual(s["code"]["line"], {"hit": 1, "total": 2, "pct": 50.0,
                                             "threshold": None, "ok": True})
        self.assertEqual(s["functional"][0]["hit"], 1)
        self.assertEqual(s["functional"][0]["total"], 2)
        self.assertEqual(s["functional"][0]["uncovered"],
                         ["cp_addr.high @ tb/demo/env/demo_pkg.sv:12"])
        rd = self.root / s["run_dir"]
        for name in ("merged.dat", "scoped.dat", "summary.json", "report.md"):
            self.assertTrue((rd / name).is_file(), name)
        self.assertEqual(len(dat.read_dat(rd / "merged.dat")), 4)
        self.assertEqual(len(dat.read_dat(rd / "scoped.dat")), 2)
        self.assertTrue((self.root / "coverage" / "results" / "history.jsonl").is_file())

    def test_threshold_failure_sets_verdict(self):
        d = self.write_dat("runs/a/coverage.dat", [self.design_line(1, 1), self.design_line(2, 0)])
        self.write_run("demo_smoke_1", "2026-12-10T10:00:00",
                       [{"test": "demo_tp01_01_dir_01", "config": "cfg_example", "seed": 1,
                         "dat": d}])
        cov = self.root / "coverage" / "demo.yaml"
        cov.parent.mkdir(parents=True, exist_ok=True)
        cov.write_text("scope: [design]\nthresholds: {line: 100}\n")
        s = run_coverage(self.root, self.project, out=self.out.append)
        self.assertEqual(s["verdict"], "fail")
        self.assertFalse(s["code"]["line"]["ok"])

    def test_gap_blocks_even_without_thresholds(self):
        d = self.write_dat("runs/a/coverage.dat", [self.design_line(1, 1)])
        self.write_run("demo_smoke_1", "2026-12-10T10:00:00",
                       [{"test": "demo_tp01_01_dir_01", "config": "cfg_example", "seed": 1,
                         "dat": d}])
        s = run_coverage(self.root, self.project, out=self.out.append)
        self.assertEqual(s["verdict"], "fail")
        self.assertEqual(s["gaps"][0]["coverage"], "cg_demo_tp01_01.cp_addr")

    def test_multi_config_needs_flag(self):
        d1 = self.write_dat("runs/a/coverage.dat", [self.design_line(1, 1)])
        d2 = self.write_dat("runs/b/coverage.dat", [self.design_line(2, 1)])
        self.write_run("demo_smoke_1", "2026-12-10T10:00:00",
                       [{"test": "t1", "config": "cfg_a", "seed": 1, "dat": d1},
                        {"test": "t2", "config": "cfg_b", "seed": 1, "dat": d2}])
        with self.assertRaises(FlowError) as ctx:
            run_coverage(self.root, self.project, out=self.out.append)
        self.assertIn("--all-configs", str(ctx.exception))
        s = run_coverage(self.root, self.project, config="cfg_a", out=self.out.append)
        self.assertEqual(s["configs"], ["cfg_a"])
        s = run_coverage(self.root, self.project, all_configs=True, out=self.out.append)
        self.assertEqual(s["configs"], ["cfg_a", "cfg_b"])

    def test_latest_run_with_coverage_is_used(self):
        old = self.write_dat("runs/old/coverage.dat", [self.design_line(1, 1)])
        new = self.write_dat("runs/new/coverage.dat", [self.design_line(2, 1)])
        self.write_run("demo_smoke_old", "2026-12-09T10:00:00",
                       [{"test": "t1", "config": "cfg_a", "seed": 1, "dat": old}])
        self.write_run("demo_smoke_new", "2026-12-10T10:00:00",
                       [{"test": "t2", "config": "cfg_a", "seed": 1, "dat": new}])
        s = run_coverage(self.root, self.project, out=self.out.append)
        self.assertEqual(s["sources"][0]["run_id"], "demo_smoke_new")

    def test_explicit_dat_and_list(self):
        d = self.write_dat("runs/a/coverage.dat", [self.design_line(1, 1)])
        s = run_coverage(self.root, self.project, dats=(str(self.root / d),), out=self.out.append)
        self.assertEqual(s["merged_points"], 1)
        listed = run_coverage(self.root, self.project, dats=(d,), list_only=True,
                              out=self.out.append)
        self.assertTrue(listed["list_only"])

    def test_missing_dat_and_missing_run(self):
        with self.assertRaises(FlowError):
            run_coverage(self.root, self.project, out=self.out.append)
        with self.assertRaises(FlowError):
            run_coverage(self.root, self.project, dats=("nope.dat",), out=self.out.append)

    def test_unsupported_backend_reports_not_implemented(self):
        root = make_repo(Path(self.tmp.name) / "vcs_repo", sim="vcs")
        with self.assertRaises(FlowError) as ctx:
            run_coverage(root, load_project(root), out=self.out.append)
        self.assertIn("未实现覆盖率收敛", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
