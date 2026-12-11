import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from xml.etree import ElementTree as ET

from dvstack.flow import FlowError
from dvstack.flow import backends as backends_mod
from dvstack.flow.backends.base import Backend
from dvstack.flow.config import load_project
from dvstack.regress.runner import run_regression
from flowutil import TEST_TMPL, make_repo

PASS = 'echo "DV_RESULT: TEST=t CONFIG=c SEED=1 STATUS=PASS"\n'
FAIL = ('echo "UVM_ERROR tb/demo/env/demo_pkg.sv(42) @ 120: uvm_test_top.env.scb [SCB_MISMATCH] data 0x1 != 0x2"\n'
        'echo "DV_RESULT: TEST=t CONFIG=c SEED=1 STATUS=FAIL"\nexit 1\n')


class FakeBackend(Backend):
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

    def seed_args(self, seed):
        return [f"+fake_seed={seed}"]

    def wave_file(self, run_dir):
        return run_dir / "trace.vcd"

    def wave_source(self, top):
        return f"module dvstack_wave_dump; // {top}\nendmodule\n"

    def coverage_db(self, run_dir):
        return run_dir / "coverage.dat"

    def coverage_plusarg(self, path):
        return f"+DV_COV={path}"


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="fake", design=False)
        for kind, case in (("random", "demo_tp01_01_rand_01"), ("directed", "demo_tp01_02_dir_01")):
            d = self.root / "tests" / "demo" / kind
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{case}.sv").write_text(TEST_TMPL.format(dut="demo", case=case))
        self.project = load_project(self.root)
        self.tl_dir = self.root / "regress" / "testlists"
        self.tl_dir.mkdir(parents=True)
        self.sim_path = self.root / "fake_sim"
        backends_mod.BACKENDS["fake"] = FakeBackend
        self.addCleanup(backends_mod.BACKENDS.pop, "fake", None)
        p = mock.patch("dvstack.regress.runner.verify", return_value="fake 1.0")
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch("dvstack.regress.runner.build", side_effect=lambda *a, **k: self.sim_path)
        p.start()
        self.addCleanup(p.stop)
        self.out = []

    def sim(self, body: str) -> Path:
        self.sim_path.write_text("#!/bin/sh\n" + body)
        self.sim_path.chmod(0o755)
        return self.sim_path

    def write_tl(self, tests: str, defaults: str = "configs: all, seeds: 1") -> Path:
        p = self.tl_dir / "demo_smoke.yaml"
        p.write_text(f"dut: demo\ntier: smoke\ndefaults: {{{defaults}}}\ntests:\n{tests}")
        return p

    def regress(self, tl: Path, **kw):
        kw.setdefault("out", self.out.append)
        return run_regression(self.root, self.project, tl, **kw)

    def test_happy_path_artifacts(self):
        self.sim(PASS)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n"
                           "  - test: demo_tp01_01_rand_01\n    seeds: 2\n")
        s = self.regress(tl, jobs=2)
        self.assertEqual(s["counts"]["jobs"], 3)
        self.assertEqual((s["counts"]["ok"], s["counts"]["bad"]), (3, 0))
        rd = self.root / s["run_dir"]
        self.assertTrue((rd / "summary.json").is_file())
        self.assertTrue((rd / "report.md").is_file())
        self.assertEqual([j["test"] for j in s["results"]],
                         ["demo_tp01_01_dir_01", "demo_tp01_01_rand_01", "demo_tp01_01_rand_01"])
        self.assertEqual([j["seed"] for j in s["results"]], [1, 1, 2])
        for r in s["results"]:
            self.assertTrue((self.root / r["log"]).is_file())
            self.assertEqual(r["verdict"], "ok")
            self.assertEqual(r["kind"], "pass")
        hist = (self.root / "regress" / "results" / "history.jsonl").read_text().splitlines()
        self.assertEqual(len(hist), 1)
        self.assertEqual(json.loads(hist[0])["ok"], 3)

    def test_fail_is_clustered(self):
        self.sim(FAIL)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n"
                           "  - test: demo_tp01_01_rand_01\n    seeds: 2\n")
        s = self.regress(tl, jobs=1)
        self.assertEqual((s["counts"]["ok"], s["counts"]["bad"]), (0, 3))
        self.assertEqual(len(s["clusters"]), 1)
        self.assertTrue(s["clusters"][0]["sig"].startswith("fail|SCB_MISMATCH|"))
        self.assertEqual(s["clusters"][0]["count"], 3)
        report = (self.root / s["run_dir"] / "report.md").read_text()
        self.assertIn("SCB_MISMATCH", report)
        self.assertIn("dv run -t demo_tp01_01_dir_01", report)

    def test_expect_fail_counts_as_ok(self):
        self.sim(FAIL)
        tl = self.write_tl("  - test: demo_tp01_02_dir_01\n    expect: fail\n")
        s = self.regress(tl)
        self.assertEqual((s["counts"]["ok"], s["counts"]["bad"]), (1, 0))
        self.assertEqual(s["results"][0]["kind"], "fail")
        self.assertIn("expected-fail", (self.root / s["run_dir"] / "report.md").read_text())

    def test_retry_only_on_crash(self):
        self.sim("if [ -e flag ]; then " + PASS + "else : > flag; exit 1; fi\n")
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n")
        s = self.regress(tl, retries=1)
        self.assertEqual(s["results"][0]["kind"], "pass")
        self.assertEqual([a["kind"] for a in s["results"][0]["attempts"]], ["crash", "pass"])

    def test_real_fail_is_not_retried(self):
        self.sim(FAIL)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n")
        s = self.regress(tl, retries=2)
        self.assertEqual(len(s["results"][0]["attempts"]), 1)

    def test_retry_all(self):
        self.sim(FAIL)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n")
        s = self.regress(tl, retries=2, retry_all=True)
        self.assertEqual(len(s["results"][0]["attempts"]), 3)

    def test_timeout_kind(self):
        self.sim("sleep 5\n")
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n")
        s = self.regress(tl, timeout=1)
        self.assertEqual(s["results"][0]["kind"], "timeout")
        self.assertEqual(s["clusters"][0]["sig"], "timeout|timeout")

    def test_parallel_matches_serial(self):
        self.sim("seed=1\n"
                 'for a in "$@"; do case "$a" in +DV_SEED=*) seed="${a#+DV_SEED=}";; esac; done\n'
                 'if [ "$seed" = 1 ]; then ' + PASS + "else " + FAIL + "fi\n")
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n"
                           "  - test: demo_tp01_01_rand_01\n    seeds: 3\n")
        serial = self.regress(tl, jobs=1)
        par = self.regress(tl, jobs=4)
        key = lambda s: sorted((r["test"], r["config"], r["seed"], r["verdict"]) for r in s["results"])
        self.assertEqual(key(serial), key(par))
        self.assertNotEqual(serial["run_id"], par["run_id"])

    def test_list_only_skips_build(self):
        tl = self.write_tl("  - test: demo_tp01_01_rand_01\n    seeds: 2\n")
        with mock.patch("dvstack.regress.runner.build", side_effect=AssertionError("built")):
            s = self.regress(tl, list_only=True)
        self.assertTrue(s["list_only"])
        self.assertEqual(len(s["jobs"]), 2)
        self.assertIn("2 job(s)", "\n".join(self.out))

    def test_only_failed_reruns_bad_jobs(self):
        self.sim(FAIL)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n"
                           "  - test: demo_tp01_01_rand_01\n    seeds: 2\n")
        first = self.regress(tl)
        self.sim(PASS)
        second = self.regress(None, only_failed=first["run_id"])
        self.assertEqual(second["counts"]["jobs"], 3)
        self.assertEqual(second["counts"]["bad"], 0)
        self.assertEqual(second["testlist"]["tier"], "smoke")

    def test_cov_collects_per_run_dat(self):
        self.sim("for a in \"$@\"; do case \"$a\" in +DV_COV=*) : > \"${a#+DV_COV=}\";; esac; done\n"
                 + PASS)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n")
        s = self.regress(tl, cov=True)
        cov = s["results"][0]["coverage"]
        self.assertTrue(cov.endswith("coverage.dat"))
        self.assertTrue((self.root / cov).is_file())
        self.assertIsNone(self.regress(tl)["results"][0]["coverage"])

    def test_wave_on_fail(self):
        self.sim("for a in \"$@\"; do case \"$a\" in +DV_WAVE=*) : > \"${a#+DV_WAVE=}\";; esac; done\n" + FAIL)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n")
        s = self.regress(tl, wave_on_fail=True)
        r = s["results"][0]
        self.assertTrue((self.root / r["wave"]).is_file())
        self.assertFalse(r["nondeterministic"])
        self.assertTrue(r["wave"].endswith("trace.vcd"))

    def test_iterations_flag_nondeterministic(self):
        self.sim("n=$(cat cnt 2>/dev/null || echo 0); echo $((n+1)) > cnt\n"
                 "if [ \"$n\" = 0 ]; then " + PASS + "else " + FAIL + "fi\n")
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n    iterations: 2\n")
        s = self.regress(tl, jobs=1)
        self.assertEqual([r["kind"] for r in s["results"]], ["pass", "fail"])
        self.assertTrue(all(r["nondeterministic"] for r in s["results"]))
        self.assertTrue(s["results"][0]["run_dir"].endswith("_i1"))

    def test_junit(self):
        self.sim(FAIL)
        tl = self.write_tl("  - test: demo_tp01_01_dir_01\n")
        out = self.root / "junit.xml"
        s = self.regress(tl, junit=out)
        suite = ET.parse(out).getroot()
        self.assertEqual(suite.get("tests"), "1")
        self.assertEqual(suite.get("failures"), "1")
        self.assertIn("SCB_MISMATCH", suite.find("testcase/failure").get("message"))
        self.assertEqual(s["counts"]["bad"], 1)

    def test_lint_error_blocks(self):
        self.sim(PASS)
        case = self.root / "tests" / "demo" / "directed" / "demo_tp01_01_dir_01.sv"
        case.write_text(case.read_text().replace("dvstack_base_test", "uvm_test"))
        with self.assertRaises(FlowError) as ctx:
            self.regress(self.write_tl("  - test: demo_tp01_01_dir_01\n"))
        self.assertIn("lint failed", str(ctx.exception))

    def test_build_failure_aborts(self):
        with mock.patch("dvstack.regress.runner.build", side_effect=FlowError("build failed")):
            with self.assertRaises(FlowError):
                self.regress(self.write_tl("  - test: demo_tp01_01_dir_01\n"))
        self.assertEqual(list((self.root / "regress" / "results").glob("*/summary.json")), [])


if __name__ == "__main__":
    unittest.main()
