import tempfile
import unittest
from pathlib import Path

from dvstack.flow.lint import lint_design_filelist, lint_filelists, lint_structure
from flowutil import make_repo


class LintStructureTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo")
        self.case = self.root / "tests" / "demo" / "directed" / "demo_tp01_01_dir_01.sv"
        self.pkg = self.root / "tb" / "demo" / "env" / "demo_pkg.sv"
        self.pkg_orig = self.pkg.read_text()

    def lint(self):
        return lint_structure(self.root, "demo", ["demo"])

    def test_clean(self):
        errors, warnings = self.lint()
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_test_must_extend_base(self):
        self.case.write_text(self.case.read_text().replace("dvstack_base_test", "uvm_test"))
        errors, _ = self.lint()
        self.assertTrue(any("must extend dvstack_base_test" in e for e in errors), errors)

    def test_test_may_extend_another_test(self):
        variant = self.root / "tests" / "demo" / "directed" / "demo_tp01_02_dir_01.sv"
        variant.write_text(
            "class demo_tp01_02_dir_01 extends demo_tp01_01_dir_01;\n"
            "  `uvm_component_utils(demo_tp01_02_dir_01)\n"
            "endclass\n")
        errors, _ = self.lint()
        self.assertEqual(errors, [])

    def test_class_name_must_match_file(self):
        self.case.write_text(self.case.read_text().replace(
            "class demo_tp01_01_dir_01", "class other_name"))
        errors, _ = self.lint()
        self.assertTrue(any("does not match file name" in e for e in errors), errors)

    def test_phase_override_rejected(self):
        self.pkg.write_text(self.pkg_orig.replace("endpackage", """
  class bad extends dvstack_base_env;
    virtual function void build_phase(uvm_phase phase);
    endfunction
  endclass
endpackage"""))
        errors, _ = self.lint()
        self.assertTrue(any("build_phase" in e for e in errors), errors)

    def test_run_test_only_in_top(self):
        self.pkg.write_text(self.pkg_orig.replace("endpackage", "  initial run_test();\nendpackage"))
        errors, _ = self.lint()
        self.assertTrue(any("run_test()" in e for e in errors), errors)

    def test_system_tasks_rejected(self):
        for call in ("$finish;", '$fatal(1, "x");', '$value$plusargs("A=%d", x);',
                     '$test$plusargs("A");'):
            with self.subTest(call=call):
                self.pkg.write_text(self.pkg_orig.replace("endpackage", f"  {call}\nendpackage"))
                errors, _ = self.lint()
                self.assertTrue(any("not allowed in user code" in e for e in errors), errors)

    def test_config_db_wildcard_rejected(self):
        self.case.write_text(self.case.read_text() + """
  function void probe();
    uvm_config_db #(virtual demo_if)::set(null, "uvm_test_top.*", "vif", vif);
  endfunction
endclass
""")
        errors, _ = self.lint()
        self.assertTrue(any("must be exact" in e for e in errors), errors)

    def test_foreign_pkg_import_warns(self):
        self.case.write_text("import other_pkg::*;\n" + self.case.read_text())
        _, warnings = self.lint()
        self.assertTrue(any("other_pkg" in w for w in warnings), warnings)

    def test_ral_pkg_import_allowed(self):
        ral = self.root / "ral"
        ral.mkdir()
        (ral / "demo_ral_pkg.sv").write_text("package demo_ral_pkg; endpackage\n")
        self.case.write_text("import demo_ral_pkg::*;\n" + self.case.read_text())
        errors, warnings = self.lint()
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_registered_component_pkg_import_allowed(self):
        (self.root / "dv.lock").write_text(
            '[[component]]\nname = "vip.apb"\nkind = "vip"\nversion = "0.1.0"\n'
            'path = "hdl/vip/apb"\nfilelist = "apb.f"\n')
        self.case.write_text("import dvstack_vip_apb_pkg::*;\n" + self.case.read_text())
        errors, warnings = self.lint()
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_unloaded_component_pkg_import_warns(self):
        self.case.write_text("import dvstack_vip_apb_pkg::*;\n" + self.case.read_text())
        _, warnings = self.lint()
        self.assertTrue(any("dvstack_vip_apb_pkg" in w for w in warnings), warnings)


class LintFormalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo")
        self.prop = self.root / "tests" / "demo" / "formal" / "demo_tp01_03_formal_01.sv"
        self.prop.parent.mkdir(parents=True, exist_ok=True)
        self.prop.write_text(
            "module demo_tp01_03_formal_01 (input logic clk, input logic rst_n);\n"
            "  always @(posedge clk) if (rst_n) a_ok: assert (1'b1);\n"
            "endmodule\n")

    def lint(self):
        return lint_structure(self.root, "demo", ["demo"])

    def test_property_file_passes(self):
        self.assertEqual(self.lint(), ([], []))

    def test_uvm_shapes_not_checked_in_formal(self):
        self.prop.write_text(
            "module demo_tp01_03_formal_01 (input logic clk);\n"
            "  function void build_phase(uvm_phase phase);\n"
            "  endfunction\n"
            "  initial run_test();\n"
            "endmodule\n")
        self.assertEqual(self.lint()[0], [])

    def test_system_tasks_still_banned_in_formal(self):
        self.prop.write_text(self.prop.read_text().replace("endmodule", "  initial $finish;\nendmodule"))
        errors, _ = self.lint()
        self.assertTrue(any("$finish" in e for e in errors), errors)


class LintFilelistTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        (self.base / "rtl").mkdir()
        (self.base / "rtl" / "a.sv").write_text("module a; endmodule\n")
        self.fl = self.base / "filelists" / "x.dv.f"
        self.fl.parent.mkdir()

    def check(self, text):
        self.fl.write_text(text)
        return lint_design_filelist(self.fl, self.base)

    def test_ok_and_defines(self):
        errors, defines = self.check("+define+WIDTH=32\n+incdir+rtl\nrtl/a.sv\n")
        self.assertEqual(errors, [])
        self.assertEqual(defines, {"WIDTH": "32"})

    def test_rejects_absolute_and_parent(self):
        errors, _ = self.check("/abs/a.sv\n../x.sv\n")
        self.assertEqual(len(errors), 2, errors)

    def test_rejects_external_f_and_pvalue(self):
        errors, _ = self.check("-f other.f\n-pvalue+W=1\n")
        flagged = [e for e in errors if "option not allowed" in e]
        self.assertEqual(len(flagged), 2, errors)

    def test_rejects_missing_path(self):
        errors, _ = self.check("rtl/missing.sv\n")
        self.assertEqual(len(errors), 1, errors)

    def test_aggregates_per_repo(self):
        self.check("+define+WIDTH=32\nrtl/a.sv\n")
        errors, defines = lint_filelists(self.base.parent, [{"name": "x", "path": self.base.name}])
        self.assertEqual(errors, [])
        self.assertEqual(defines, {"x": {"WIDTH": "32"}})

    def component_errors(self, text):
        d = self.base / "comp"
        d.mkdir(exist_ok=True)
        (d / "a.sv").write_text("module a; endmodule\n")
        (d / "x.f").write_text(text)
        errors, _ = lint_filelists(self.base, [], [{"name": "lib.x", "kind": "lib",
                                                   "path": "comp", "filelist": "x.f"}])
        return errors

    def test_component_filelist_ok(self):
        self.assertEqual(self.component_errors("a.sv\n"), [])

    def test_component_rejects_absolute_and_parent(self):
        errors = self.component_errors("/abs/a.sv\n../x.sv\n")
        self.assertEqual(len(errors), 2, errors)

    def test_component_rejects_unknown_option(self):
        errors = self.component_errors("-f other.f\n")
        self.assertTrue(any("option not allowed" in e for e in errors), errors)

    def test_component_rejects_missing_path(self):
        errors = self.component_errors("missing.sv\n")
        self.assertTrue(any("path not found" in e for e in errors), errors)

    def test_component_filelist_not_found(self):
        errors, _ = lint_filelists(self.base, [], [{"name": "lib.ghost", "kind": "lib",
                                                    "path": "comp", "filelist": "ghost.f"}])
        self.assertTrue(any("not found" in e for e in errors), errors)

    def test_vip_component_filelist_resolves_in_package(self):
        errors, _ = lint_filelists(self.base, [], [{"name": "vip.apb", "kind": "vip",
                                                    "path": "hdl/vip/apb", "filelist": "apb.f"}])
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
