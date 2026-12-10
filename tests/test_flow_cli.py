import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dvstack.cli import main
from flowutil import make_repo


class CliFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="vcs")
        self.cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.cwd)

    def dv(self, *args) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = main(list(args))
        return rc, out.getvalue()

    def test_lint_ok(self):
        rc, out = self.dv("lint")
        self.assertEqual(rc, 0)
        self.assertIn("lint: OK", out)

    def test_lint_reports_violation(self):
        case = self.root / "tests" / "demo" / "directed" / "demo_tp01_01_dir_01.sv"
        case.write_text(case.read_text().replace("dvstack_base_test", "uvm_test"))
        rc, out = self.dv("lint")
        self.assertEqual(rc, 1)
        self.assertIn("ERROR", out)

    def test_lint_filelist(self):
        rc, out = self.dv("lint", "filelist")
        self.assertEqual(rc, 0)
        self.assertIn("lint filelist: OK", out)

    def test_sync_then_lock(self):
        rc, out = self.dv("sync")
        self.assertEqual(rc, 0)
        self.assertTrue((self.root / "dv.lock").is_file())

    def test_build_without_lock_fails(self):
        with mock.patch("dvstack.flow.build.verify", return_value=""):
            rc, out = self.dv("build")
        self.assertEqual(rc, 1)
        self.assertIn("dv sync", out)

    def test_run_requires_test(self):
        rc, out = self.dv("run")
        self.assertEqual(rc, 1)
        self.assertIn("-t/--test", out)

    def test_outside_repo_fails(self):
        os.chdir(self.tmp.name)
        rc, out = self.dv("lint")
        self.assertEqual(rc, 1)
        self.assertIn("dv.toml not found", out)

    def test_wave_file_opens_viewer(self):
        trace = self.root / "trace.vcd"
        trace.write_text("")
        with mock.patch("dvstack.cli.open_wave") as ow:
            rc, _ = self.dv("wave", "--file", str(trace))
        self.assertEqual(rc, 0)
        self.assertEqual(ow.call_args.args[1], trace)

    def test_wave_requires_target(self):
        rc, out = self.dv("wave")
        self.assertEqual(rc, 1)
        self.assertIn("--file", out)

    def test_formal_without_testplan_fails(self):
        cfg = self.root / "tb" / "demo" / "configs"
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "default.yaml").write_text("name: default\n")
        rc, out = self.dv("formal", "--config", "default", "--list")
        self.assertEqual(rc, 1)
        self.assertIn("testplan/demo_testplan.yaml", out)

    def test_coverage_rejects_backend_without_support(self):
        rc, out = self.dv("coverage")
        self.assertEqual(rc, 1)
        self.assertIn("未实现覆盖率收敛", out)

    def test_build_cov_rejects_backend_without_support(self):
        with mock.patch("dvstack.flow.build.verify", return_value=""):
            rc, out = self.dv("build", "--cov")
        self.assertEqual(rc, 1)
        self.assertIn("未实现覆盖率收敛", out)

    def test_coverage_without_run_points_at_regress(self):
        os.chdir(make_repo(Path(self.tmp.name) / "vrepo", sim="verilator"))
        rc, out = self.dv("coverage")
        self.assertEqual(rc, 1)
        self.assertIn("dv regress --cov", out)

    def test_gate_without_testplan_fails(self):
        rc, out = self.dv("gate")
        self.assertEqual(rc, 1)
        self.assertIn("testplan/demo_testplan.yaml", out)

    def test_gate_list_reports_missing_sources(self):
        (self.root / "testplan").mkdir(parents=True, exist_ok=True)
        (self.root / "testplan" / "demo_testplan.yaml").write_text(
            "dut: demo\nversion: 0.1\nfeatures: []\n")
        rc, out = self.dv("gate", "--list")
        self.assertEqual(rc, 0)
        self.assertIn("[regress] source: (无)", out)
        self.assertFalse((self.root / "signoff" / "results").exists())

    def test_gate_fails_without_results(self):
        (self.root / "testplan").mkdir(parents=True, exist_ok=True)
        (self.root / "testplan" / "demo_testplan.yaml").write_text(
            "dut: demo\nversion: 0.1\nfeatures: []\n")
        rc, out = self.dv("gate")
        self.assertEqual(rc, 1)
        self.assertIn("FAIL", out)
        self.assertTrue((self.root / "signoff" / "results").is_dir())


if __name__ == "__main__":
    unittest.main()
