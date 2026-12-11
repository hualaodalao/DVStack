import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dvstack.flow import FlowError
from dvstack.flow.backends import get_backend
from dvstack.flow.config import load_project, load_tb_config
from dvstack.flow.run import DV_RESULT_RE, find_test, plusargs, run, run_dir
from flowutil import make_repo


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="verilator", design=False)
        self.project = load_project(self.root)
        self.sim = self.root / "fake_sim"

    def fake_sim(self, body: str) -> Path:
        self.sim.write_text("#!/bin/sh\n" + body)
        self.sim.chmod(0o755)
        return self.sim

    def run_test(self, body: str, **kw):
        with mock.patch("dvstack.flow.run.build", return_value=self.fake_sim(body)):
            return run(self.root, self.project, "demo", "default", "demo_tp01_01_dir_01", 1, **kw)

    def test_run_dir_layout(self):
        rd = run_dir(self.root, "demo", "cfg_a", "t", 3)
        self.assertEqual(rd.relative_to(self.root).as_posix(),
                         "regress/results/runs/demo/cfg_a/t_s3")

    def test_find_test(self):
        self.assertTrue(find_test(self.root, "demo", "demo_tp01_01_dir_01").is_file())
        with self.assertRaises(FlowError):
            find_test(self.root, "demo", "nope")

    def test_plusargs(self):
        cfg = {"plusargs": {"N_WRITES": 6, "EN": True}, "clk_ns": 10, "rst_ns": 20}
        args = plusargs("t", "cfg_a", 3, cfg, Path("/tmp/result.yaml"), Path("/tmp/w.vcd"))
        self.assertIn("+UVM_TESTNAME=t", args)
        self.assertIn("+UVM_SEED=3", args)
        self.assertIn("+DV_TEST=t", args)
        self.assertIn("+DV_CFG=cfg_a", args)
        self.assertIn("+DV_SEED=3", args)
        self.assertIn("+DV_PA_N_WRITES=6", args)
        self.assertIn("+DV_PA_EN=1", args)
        self.assertIn("+DV_CLK_NS=10", args)
        self.assertIn("+DV_RST_NS=20", args)
        self.assertIn("+DV_RESULT_FILE=/tmp/result.yaml", args)
        self.assertIn("+DV_WAVE=/tmp/w.vcd", args)

    def test_result_re(self):
        m = DV_RESULT_RE.search("DV_RESULT: TEST=t CONFIG=c SEED=12 STATUS=FAIL")
        self.assertEqual(m.groups(), ("t", "c", "12", "FAIL"))

    def test_pass(self):
        res = self.run_test('echo "DV_RESULT: TEST=demo_tp01_01_dir_01 CONFIG=default SEED=1 STATUS=PASS"\n')
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["rc"], 0)
        self.assertTrue(res["log"].is_file())

    def test_fail_status(self):
        res = self.run_test('echo "DV_RESULT: TEST=t CONFIG=default SEED=1 STATUS=FAIL"\nexit 1\n')
        self.assertEqual(res["status"], "FAIL")

    def test_pass_status_with_nonzero_rc(self):
        res = self.run_test('echo "DV_RESULT: TEST=t CONFIG=default SEED=1 STATUS=PASS"\nexit 3\n')
        self.assertEqual(res["status"], "FAIL")

    def test_missing_result_line(self):
        res = self.run_test("echo done\n")
        self.assertEqual(res["status"], "FAIL")
        self.assertIn("no DV_RESULT", res["reason"])

    def test_timeout(self):
        res = self.run_test("sleep 5\n", timeout=1)
        self.assertEqual(res["status"], "FAIL")
        self.assertTrue(res["timed_out"])

    def test_wave_plusarg_passed(self):
        res = self.run_test(
            'echo "$@" > args.txt\n'
            'echo "DV_RESULT: TEST=t CONFIG=default SEED=1 STATUS=PASS"\n', wave=True)
        self.assertEqual(res["status"], "PASS")
        self.assertIsNone(res["wave"])
        self.assertIn("+DV_WAVE=", (self.root / "args.txt").read_text())

    def test_tb_config_plusargs_reach_sim(self):
        cfgs = self.root / "tb" / "demo" / "configs"
        cfgs.mkdir()
        (cfgs / "cfg_a.yaml").write_text("name: cfg_a\nplusargs: {N_WRITES: 6}\n")
        with mock.patch("dvstack.flow.run.build", return_value=self.fake_sim('echo "$@" > args.txt\n')):
            run(self.root, self.project, "demo", "cfg_a", "demo_tp01_01_dir_01", 1)
        self.assertIn("+DV_PA_N_WRITES=6", (self.root / "args.txt").read_text())

    def test_simulator_seed_reaches_sim(self):
        with mock.patch("dvstack.flow.run.build", return_value=self.fake_sim('echo "$@" > args.txt\n')):
            run(self.root, self.project, "demo", "default", "demo_tp01_01_dir_01", 7)
        self.assertIn("+verilator+seed+7", (self.root / "args.txt").read_text())

    def test_seed_args_never_zero(self):
        self.assertEqual(get_backend("verilator", {}).seed_args(3), ["+verilator+seed+3"])
        self.assertEqual(get_backend("verilator", {}).seed_args(0), ["+verilator+seed+1"])
        self.assertEqual(get_backend("vcs", {}).seed_args(3), ["+ntb_random_seed=3"])

    def test_load_tb_config_default(self):
        self.assertEqual(load_tb_config(self.root, "demo", "default")["plusargs"], {})


if __name__ == "__main__":
    unittest.main()
