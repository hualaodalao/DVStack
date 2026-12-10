import os
import tempfile
import unittest
from pathlib import Path

from dvstack.cli import main


class InitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "demo_dv"
        rc = main(["init", str(self.root), "--dut", "workerbee"])
        self.assertEqual(rc, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_layout(self):
        for d in [
            "tb/workerbee/top", "tb/workerbee/wrappers", "tb/workerbee/configs", "tb/workerbee/agents", "tb/workerbee/env",
            "tb/soc/env", "tests/workerbee/directed", "tests/workerbee/random", "tests/workerbee/c", "tests/workerbee/formal",
            "c_cases/workerbee/common", "c_cases/workerbee/golden", "c_cases/workerbee/selftest",
            "formal", "signoff", "testplan", "regress/testlists", "build", "regress/results",
            "coverage", ".dv",
        ]:
            self.assertTrue((self.root / d).is_dir(), d)

    def test_files_rendered(self):
        toml = (self.root / "dv.toml").read_text()
        self.assertIn('name = "demo_dv"', toml)
        self.assertIn('duts  = ["workerbee"]', toml)
        self.assertTrue((self.root / "tb/workerbee/configs/cfg_example.yaml").is_file())
        self.assertIn("hdl/rtl_wrap/wrap.sv.tmpl",
                      (self.root / "tb/workerbee/wrappers/README.md").read_text())
        for f in ["top/workerbee_if.sv", "top/workerbee_top.sv", "env/workerbee_pkg.sv", "workerbee_tb.f"]:
            self.assertTrue((self.root / "tb/workerbee" / f).is_file(), f)
        pkg = (self.root / "tb/workerbee/env/workerbee_pkg.sv").read_text()
        self.assertIn("class workerbee_env extends dvstack_base_env", pkg)
        self.assertNotIn("$dut", pkg)
        case = (self.root / "tests/workerbee/random/workerbee_tp01_01_rand_01.sv").read_text()
        self.assertIn("virtual function dvstack_cfg_base create_cfg()", case)
        self.assertTrue((self.root / ".gitignore").is_file())
        self.assertTrue((self.root / ".agent/CONTEXT.md").is_file())
        mk = (self.root / "Makefile").read_text()
        self.assertIn("DUT ?= workerbee", mk)
        self.assertIn("$(firstword $(notdir", mk)
        self.assertNotIn("$dut", mk)

    def test_formal_readme_rendered(self):
        readme = self.root / "formal" / "README.md"
        self.assertTrue(readme.is_file())
        text = readme.read_text()
        self.assertIn("tests/<dut>/formal", text)
        self.assertIn("formal/<dut>.yaml", text)
        self.assertNotIn("$dut", text)

    def test_coverage_readme_rendered(self):
        readme = self.root / "coverage" / "README.md"
        self.assertTrue(readme.is_file())
        text = readme.read_text()
        self.assertIn("coverage/<dut>.yaml", text)
        self.assertIn("--cov", text)
        self.assertIn("scoped.dat", text)
        self.assertNotIn("$dut", text)

    def test_signoff_readme_rendered(self):
        readme = self.root / "signoff" / "README.md"
        self.assertTrue(readme.is_file())
        text = readme.read_text()
        self.assertIn("signoff/<dut>.yaml", text)
        self.assertIn("dv gate", text)
        self.assertIn("expires", text)
        self.assertNotIn("$dut", text)

    def test_gitignore_covers_run_artifacts(self):
        text = (self.root / ".gitignore").read_text()
        for d in ["regress/results/", "formal/results/", "coverage/results/", "signoff/results/"]:
            self.assertIn(d, text)

    def test_refuses_existing(self):
        self.assertEqual(main(["init", str(self.root), "--dut", "x"]), 1)

    def test_sync_without_design_fails(self):
        toml = (self.root / "dv.toml").read_text()
        # sim=vcs 避免测试联网拉 UVM；去掉 [[design]] 让 sync 走确定性错误路径
        (self.root / "dv.toml").write_text(
            toml.split("[[design]]")[0].replace('sim   = "verilator"', 'sim   = "vcs"'))
        cwd = Path.cwd()
        os.chdir(self.root)
        try:
            self.assertEqual(main(["sync"]), 1)
        finally:
            os.chdir(cwd)


if __name__ == "__main__":
    unittest.main()
