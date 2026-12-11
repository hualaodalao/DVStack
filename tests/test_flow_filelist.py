import tempfile
import unittest
from pathlib import Path

from dvstack.flow import FlowError
from dvstack.flow.backends import get_backend
from dvstack.flow.config import PKG_DIR, load_tb_config
from dvstack.flow.filelist import build_filelist, define_conflicts
from dvstack.flow.toolchain import load_toolchain
from flowutil import make_repo


class FilelistTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="verilator")
        uvm = self.root / ".tools" / "verilator-uvm" / "src"
        uvm.mkdir(parents=True)
        (uvm / "uvm_pkg.sv").write_text("package uvm_pkg; endpackage\n")
        self.lock = {
            "uvm": {"url": "u", "path": ".tools/verilator-uvm"},
            "design": [{"name": "demo", "local": True, "path": "design"}],
        }
        self.backend = get_backend("verilator", load_toolchain())

    def build(self, tb_cfg=None):
        cfg = tb_cfg or load_tb_config(self.root, "demo", "default")
        return build_filelist(self.root, self.lock, "demo", cfg, self.backend)

    def test_order_and_absolute_paths(self):
        lines, files = self.build()
        text = "\n".join(lines)
        self.assertLess(text.index("# uvm\n"), text.index("# uvm_lib"))
        self.assertLess(text.index("# uvm_lib"), text.index("# design demo"))
        self.assertLess(text.index("# design demo"), text.index("# tb"))
        self.assertLess(text.index("# tb"), text.index("# tests"))
        self.assertIn("+define+UVM_NO_DPI", lines)
        self.assertTrue(str((self.root / "design" / "rtl" / "demo_dut.sv").resolve()) in files)
        self.assertTrue(str((self.root / "tests" / "demo" / "directed" / "demo_tp01_01_dir_01.sv").resolve()) in files)
        for f in files:
            self.assertTrue(Path(f).is_absolute(), f)
            self.assertTrue(Path(f).is_file(), f)

    def test_tb_config_defines_and_params(self):
        cfgs = self.root / "tb" / "demo" / "configs"
        cfgs.mkdir()
        (cfgs / "cfg_a.yaml").write_text("name: cfg_a\ndefines: {WIDTH: 32}\nparams: {DEPTH: 8}\n")
        lines, _ = self.build(load_tb_config(self.root, "demo", "cfg_a"))
        self.assertIn("+define+WIDTH=32", lines)
        self.assertIn("-GDEPTH=8", self.backend.param_args({"DEPTH": 8}))

    def test_missing_tb_filelist(self):
        (self.root / "tb" / "demo" / "demo_tb.f").unlink()
        with self.assertRaises(FlowError):
            self.build()

    def test_missing_design_filelist(self):
        (self.root / "design" / "filelists" / "demo.dv.f").unlink()
        with self.assertRaises(FlowError):
            self.build()

    def test_define_conflicts(self):
        self.assertEqual(define_conflicts({"W": 32}, {"demo": {"W": "32"}}), [])
        errs = define_conflicts({"W": 32}, {"demo": {"W": "16"}})
        self.assertEqual(len(errs), 1)
        self.assertIn("define W", errs[0])

    def test_ral_section_between_design_and_tb(self):
        ral = self.root / "ral"
        ral.mkdir()
        (ral / "b_ral_pkg.sv").write_text("package b_ral_pkg; endpackage\n")
        (ral / "a_ral_pkg.sv").write_text("package a_ral_pkg; endpackage\n")
        lines, files = self.build()
        text = "\n".join(lines)
        self.assertLess(text.index("# design demo"), text.index("# ral"))
        self.assertLess(text.index("# ral"), text.index("# tb"))
        ral_lines = [ln for ln in lines if ln.endswith("_ral_pkg.sv")]
        self.assertEqual([Path(ln).name for ln in ral_lines], ["a_ral_pkg.sv", "b_ral_pkg.sv"])
        for ln in ral_lines:
            self.assertIn(ln, files)

    def test_no_ral_dir_no_section(self):
        lines, _ = self.build()
        self.assertFalse(any(ln == "# ral" for ln in lines))

    def test_component_section_between_uvm_lib_and_design(self):
        self.lock["component"] = [{"name": "vip.apb", "kind": "vip", "version": "0.1.0",
                                   "path": "hdl/vip/apb", "filelist": "apb.f"}]
        lines, files = self.build()
        text = "\n".join(lines)
        self.assertLess(text.index("# uvm_lib"), text.index("# component apb.f"))
        self.assertLess(text.index("# component apb.f"), text.index("# design demo"))
        if_path = str((PKG_DIR / "hdl" / "vip" / "apb" / "dvstack_vip_apb_if.sv").resolve())
        pkg_path = str((PKG_DIR / "hdl" / "vip" / "apb" / "dvstack_vip_apb_pkg.sv").resolve())
        self.assertIn(if_path, files)
        self.assertIn(pkg_path, files)
        self.assertLess(lines.index(if_path), lines.index(pkg_path))

    def test_missing_component_filelist(self):
        self.lock["component"] = [{"name": "vip.ghost", "kind": "vip", "version": "0.1.0",
                                   "path": "hdl/vip/ghost", "filelist": "ghost.f"}]
        with self.assertRaises(FlowError):
            self.build()


if __name__ == "__main__":
    unittest.main()
