import tempfile
import unittest
from pathlib import Path

from dvstack.flow import FlowError
from dvstack.flow.config import (find_repo_root, load_project, load_tb_config, plusarg_value,
                                 resolve_config, resolve_dut)
from flowutil import make_repo


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo")

    def test_find_repo_root(self):
        self.assertEqual(find_repo_root(self.root / "tb"), self.root.resolve())
        with self.assertRaises(FlowError):
            find_repo_root(Path(self.tmp.name))

    def test_resolve_dut(self):
        project = load_project(self.root)
        self.assertEqual(resolve_dut(project, None), "demo")
        self.assertEqual(resolve_dut(project, "demo"), "demo")
        with self.assertRaises(FlowError):
            resolve_dut(project, "other")

    def test_resolve_dut_requires_flag_when_multiple(self):
        (self.root / "dv.toml").write_text(
            '[project]\nname = "x"\nduts = ["a", "b"]\nsim = "vcs"\n')
        with self.assertRaises(FlowError):
            resolve_dut(load_project(self.root), None)

    def test_resolve_config(self):
        self.assertEqual(resolve_config(self.root, "demo", None), "default")
        cfgs = self.root / "tb" / "demo" / "configs"
        cfgs.mkdir(parents=True)
        (cfgs / "cfg_a.yaml").write_text("name: cfg_a\n")
        self.assertEqual(resolve_config(self.root, "demo", None), "cfg_a")
        (cfgs / "cfg_b.yaml").write_text("name: cfg_b\n")
        with self.assertRaises(FlowError):
            resolve_config(self.root, "demo", None)
        self.assertEqual(resolve_config(self.root, "demo", "cfg_b"), "cfg_b")
        with self.assertRaises(FlowError):
            resolve_config(self.root, "demo", "cfg_missing")

    def test_load_tb_config(self):
        cfgs = self.root / "tb" / "demo" / "configs"
        cfgs.mkdir(parents=True)
        (cfgs / "cfg_a.yaml").write_text(
            "name: cfg_a\ndefines: {WIDTH: 32}\nparams: {DEPTH: 8}\n"
            "plusargs: {FEATURE: fp8, EN: true}\nclk_ns: 10\nrst_ns: 20\n")
        cfg = load_tb_config(self.root, "demo", "cfg_a")
        self.assertEqual(cfg["defines"], {"WIDTH": 32})
        self.assertEqual(cfg["params"], {"DEPTH": 8})
        self.assertEqual(cfg["plusargs"], {"FEATURE": "fp8", "EN": True})
        self.assertEqual((cfg["clk_ns"], cfg["rst_ns"]), (10, 20))
        with self.assertRaises(FlowError):
            load_tb_config(self.root, "demo", "cfg_missing")

    def test_plusarg_value(self):
        self.assertEqual(plusarg_value(True), "1")
        self.assertEqual(plusarg_value(False), "0")
        self.assertEqual(plusarg_value(6), "6")
        self.assertEqual(plusarg_value(1.5), "1.5")
        self.assertEqual(plusarg_value("fp8"), "fp8")


if __name__ == "__main__":
    unittest.main()
