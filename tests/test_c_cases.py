import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dvstack.flow import FlowError
from dvstack.flow import backends as backends_mod
from dvstack.flow.backends.base import Backend
from dvstack.flow.backends.vcs import VcsBackend
from dvstack.flow.backends.verilator import VerilatorBackend
from dvstack.flow.build import build
from dvstack.flow.config import load_project
from dvstack.flow.csrc import (C_API_DIR, c_sources, ctrl_bind_source, ctrl_pkg_source,
                              dispatch_source)
from dvstack.flow.lint import lint_c_cases
from flowutil import TEST_TMPL, make_repo

CASE = "demo_tp01_05_c_01"
LOCK = '[[design]]\nname = "demo"\nlocal = true\npath = "design"\n'
SELFTEST_C = """#include "dvstack_c_plat.h"

DVSTACK_C_API int {case}_main(void) {{
  dv_write32(3, 0x5A);
  dv_status(DV_STATUS_PASS);
  return 0;
}}
"""
GOLDEN_C = """#include "dvstack_c_plat.h"

DVSTACK_C_API unsigned int model_read(unsigned int addr) {{ return addr; }}
"""


def make_c_repo(root: Path, dut: str = "demo", sim: str = "vcs") -> Path:
    make_repo(root, dut=dut, sim=sim)
    cdir = root / "tests" / dut / "c"
    cdir.mkdir(parents=True, exist_ok=True)
    (cdir / f"{CASE}.sv").write_text(TEST_TMPL.format(dut=dut, case=CASE))
    sel = root / "c_cases" / dut / "selftest" / CASE
    sel.mkdir(parents=True, exist_ok=True)
    (sel / f"{CASE}.c").write_text(SELFTEST_C.format(case=CASE))
    golden = root / "c_cases" / dut / "golden"
    golden.mkdir(parents=True, exist_ok=True)
    (golden / "model.c").write_text(GOLDEN_C)
    pkg = root / "tb" / dut / "env" / f"{dut}_pkg.sv"
    pkg.write_text(pkg.read_text().replace(
        "  import dvstack_pkg::*;",
        '  import dvstack_pkg::*;\n'
        '  import "DPI-C" function int unsigned model_read(input int unsigned addr);'))
    return root


class CSourcesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_c_repo(Path(self.tmp.name) / "repo")

    def test_collects_sources_headers_incdirs_and_entries(self):
        sources, headers, incdirs, cases = c_sources(self.root, "demo")
        self.assertEqual(cases, [CASE])
        self.assertIn(self.root / "c_cases" / "demo" / "golden" / "model.c", sources)
        self.assertIn(self.root / "c_cases" / "demo" / "selftest" / CASE / f"{CASE}.c", sources)
        self.assertIn(C_API_DIR / "dvstack_c_plat.c", sources)
        self.assertEqual(headers, [])
        self.assertEqual(incdirs[-1], C_API_DIR)
        self.assertIn(self.root / "c_cases" / "demo" / "selftest" / CASE, incdirs)

    def test_common_dir_comes_first(self):
        common = self.root / "c_cases" / "demo" / "common"
        common.mkdir()
        (common / "regs.h").write_text("#define DEPTH 8\n")
        _, headers, incdirs, _ = c_sources(self.root, "demo")
        self.assertEqual(incdirs[0], common)
        self.assertEqual(headers, [common / "regs.h"])

    def test_empty_without_c_cases(self):
        self.assertEqual(c_sources(self.root / "nope", "demo"), ([], [], [], []))

    def test_dispatch_source_lists_entries(self):
        text = dispatch_source([CASE])
        self.assertIn(f"DVSTACK_C_API int {CASE}_main(void);", text)
        self.assertIn(f'strcmp(name, "{CASE}_main") == 0', text)
        self.assertIn("return -1;", text)

    def test_dispatch_source_without_entries(self):
        text = dispatch_source([])
        self.assertNotIn("strcmp", text)
        self.assertIn("return -1;", text)

    def test_ctrl_sources_keep_dpi_out_of_uvm_lib(self):
        pkg = ctrl_pkg_source()
        self.assertIn('import "DPI-C" function void dvstack_c_start', pkg)
        self.assertIn("extends dvstack_pkg::dvstack_c_ctrl_base", pkg)
        self.assertIn("static function dvstack_c_ctrl_impl create();", pkg)
        bind = ctrl_bind_source("demo_top")
        self.assertIn("dvstack_pkg::dvstack_c_ctrl_base::set(", bind)
        self.assertIn("bind demo_top dvstack_c_ctrl_bind", bind)


class BackendCTest(unittest.TestCase):
    def test_verilator_and_vcs_pass_sources_on_command_line(self):
        for backend in (VerilatorBackend({}), VcsBackend({})):
            with self.subTest(backend=backend.name):
                args = backend.c_build_args([Path("/a/b.c")], [Path("/inc")])
                self.assertIn("/a/b.c", args)
                self.assertIn("-CFLAGS", args)
                self.assertTrue(any("-I/inc" in a for a in args))
                self.assertIn("-pthread", args)

    def test_base_backend_rejects_c(self):
        backend = Backend({})
        with self.assertRaises(FlowError):
            backend.require_c()
        with self.assertRaises(FlowError):
            backend.c_build_args([], [])


class LintCCasesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_c_repo(Path(self.tmp.name) / "repo")
        self.selftest = self.root / "c_cases" / "demo" / "selftest" / CASE / f"{CASE}.c"
        self.golden = self.root / "c_cases" / "demo" / "golden" / "model.c"

    def lint(self):
        return lint_c_cases(self.root, "demo")

    def test_clean(self):
        errors, warnings = self.lint()
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_simulator_header_rejected(self):
        self.selftest.write_text('#include "verilated.h"\n' + self.selftest.read_text())
        errors, _ = self.lint()
        self.assertTrue(any("simulator header" in e for e in errors), errors)

    def test_main_rejected(self):
        self.selftest.write_text("int main(void) { return 0; }\n" + self.selftest.read_text())
        errors, _ = self.lint()
        self.assertTrue(any("main()" in e for e in errors), errors)

    def test_entry_symbol_required(self):
        self.selftest.write_text(self.selftest.read_text().replace(f"{CASE}_main", "other_main"))
        errors, _ = self.lint()
        self.assertTrue(any("entry int" in e for e in errors), errors)

    def test_selftest_dir_must_be_a_c_case(self):
        bad = self.root / "c_cases" / "demo" / "selftest" / "demo_tp01_01_dir_01"
        bad.mkdir()
        (bad / "demo_tp01_01_dir_01.c").write_text("int demo_tp01_01_dir_01_main(void) { return 0; }\n")
        errors, _ = self.lint()
        self.assertTrue(any("must be a c case" in e for e in errors), errors)

    def test_c_case_without_selftest_rejected(self):
        (self.root / "c_cases" / "demo" / "selftest" / CASE / f"{CASE}.c").unlink()
        errors, _ = self.lint()
        self.assertTrue(any("missing c_cases/demo/selftest" in e for e in errors), errors)

    def test_dpi_import_outside_tb_and_c_tests_rejected(self):
        directed = self.root / "tests" / "demo" / "directed" / "demo_tp01_01_dir_01.sv"
        directed.write_text(directed.read_text() +
                            '\nimport "DPI-C" function int unsigned model_read(input int unsigned a);\n')
        errors, _ = self.lint()
        self.assertTrue(any('import "DPI-C" is only allowed' in e for e in errors), errors)

    def test_dpi_visible_symbol_needs_c_linkage(self):
        self.golden.write_text(self.golden.read_text().replace("DVSTACK_C_API ", ""))
        errors, _ = self.lint()
        self.assertTrue(any("C linkage" in e for e in errors), errors)

    def test_unused_golden_only_warns(self):
        pkg = self.root / "tb" / "demo" / "env" / "demo_pkg.sv"
        pkg.write_text(pkg.read_text().replace(
            '  import "DPI-C" function int unsigned model_read(input int unsigned addr);\n', ""))
        errors, warnings = self.lint()
        self.assertEqual(errors, [])
        self.assertTrue(any("no function is imported" in w for w in warnings), warnings)


SHARED_DRV_C = """#include "dvstack_c_plat.h"
#include "demo_drv.h"

DVSTACK_C_API unsigned int shared_read(unsigned int addr) {{ return addr; }}
"""


class SharedCCasesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_c_repo(Path(self.tmp.name) / "repo")
        self.shared = self.root / "c_cases" / "_shared"
        (self.shared / "inc").mkdir(parents=True)
        (self.shared / "demo_drv.h").write_text("#define DEMO_ID 0x534F4344u\n")
        (self.shared / "inc" / "demo_reg.h").write_text("#define DEMO_CTRL 0x0Cu\n")
        (self.shared / "demo_drv.c").write_text(SHARED_DRV_C)
        pkg = self.root / "tb" / "demo" / "env" / "demo_pkg.sv"
        pkg.write_text(pkg.read_text().replace(
            "  import dvstack_pkg::*;",
            '  import dvstack_pkg::*;\n'
            '  import "DPI-C" function int unsigned shared_read(input int unsigned addr);'))

    def lint(self):
        return lint_c_cases(self.root, "demo")

    def test_sources_headers_and_incdirs(self):
        sources, headers, incdirs, cases = c_sources(self.root, "demo")
        self.assertIn(self.shared / "demo_drv.c", sources)
        self.assertIn(self.shared / "demo_drv.h", headers)
        self.assertIn(self.shared / "inc" / "demo_reg.h", headers)
        self.assertIn(self.shared, incdirs)
        self.assertIn(self.shared / "inc", incdirs)
        self.assertEqual(incdirs[-1], C_API_DIR)
        self.assertEqual(cases, [CASE])

    def test_ignored_without_dut_c_cases(self):
        import shutil

        shutil.rmtree(self.root / "c_cases" / "demo")
        shutil.rmtree(self.root / "tests" / "demo" / "c")
        self.assertEqual(c_sources(self.root, "demo"), ([], [], [], []))
        self.assertEqual(self.lint(), ([], []))

    def test_clean(self):
        self.assertEqual(self.lint(), ([], []))

    def test_simulator_header_rejected(self):
        (self.shared / "demo_drv.c").write_text('#include "verilated.h"\n' + SHARED_DRV_C)
        errors, _ = self.lint()
        self.assertTrue(any("simulator header" in e and "_shared" in e for e in errors), errors)

    def test_main_rejected(self):
        (self.shared / "demo_drv.c").write_text("int main(void) { return 0; }\n" + SHARED_DRV_C)
        errors, _ = self.lint()
        self.assertTrue(any("main() is not allowed" in e and "_shared" in e for e in errors), errors)

    def test_entry_symbol_rejected(self):
        (self.shared / "demo_drv.c").write_text(
            "int demo_tp01_09_c_01_main(void) { return 0; }\n" + SHARED_DRV_C)
        errors, _ = self.lint()
        self.assertTrue(any("_main entry is only allowed" in e for e in errors), errors)

    def test_dpi_visible_symbol_needs_c_linkage(self):
        (self.shared / "demo_drv.c").write_text(SHARED_DRV_C.replace("DVSTACK_C_API ", ""))
        errors, _ = self.lint()
        self.assertTrue(any("C linkage" in e and "_shared" in e for e in errors), errors)


class CountingBackend(Backend):
    name = "fake"
    c_supported = True
    builds: list = []
    c_args: list = []

    def uvm_lines(self, root, lock):
        return []

    def param_args(self, params):
        return []

    def build_cmd(self, build_dir, files_f, top, params):
        CountingBackend.builds.append(top)
        out = self.binary(build_dir, top)
        return ["sh", "-c", f"printf '#!/bin/sh\\necho fake\\n' > {out} && chmod +x {out}"]

    def binary(self, build_dir, top):
        return build_dir / "fake_sim"

    def wave_file(self, run_dir):
        return run_dir / "trace.vcd"

    def wave_source(self, top):
        return f"module dvstack_wave_dump; // {top}\nendmodule\n"

    def c_build_args(self, sources, include_dirs):
        CountingBackend.c_args.append(([str(s) for s in sources], [str(d) for d in include_dirs]))
        return [str(s) for s in sources]


class BuildCTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_c_repo(Path(self.tmp.name) / "repo", sim="fake")
        (self.root / "dv.lock").write_text(LOCK)
        self.project = load_project(self.root)
        CountingBackend.builds = []
        CountingBackend.c_args = []
        backends_mod.BACKENDS["fake"] = CountingBackend
        self.addCleanup(backends_mod.BACKENDS.pop, "fake", None)
        patcher = mock.patch("dvstack.flow.build.verify", return_value="")
        patcher.start()
        self.addCleanup(patcher.stop)

    def build(self):
        return build(self.root, self.project, "demo", "default")

    def test_generated_ctrl_in_files_f_and_c_sources_on_command_line(self):
        self.build()
        bd = self.root / "build" / "demo" / "default"
        files_f = (bd / "files.f").read_text()
        self.assertIn("dvstack_c_ctrl_pkg.sv", files_f)
        self.assertIn("dvstack_c_ctrl_bind.sv", files_f)
        self.assertNotIn(".c\n", files_f)
        sources, incdirs = CountingBackend.c_args[0]
        self.assertTrue(any(s.endswith("dvstack_c_dispatch.c") for s in sources))
        self.assertTrue(any(s.endswith("dvstack_c_plat.c") for s in sources))
        self.assertIn(str(C_API_DIR), incdirs)

    def test_shared_sources_on_command_line(self):
        shared = self.root / "c_cases" / "_shared"
        shared.mkdir()
        (shared / "drv.c").write_text("int dv_shared_helper(void) { return 0; }\n")
        self.build()
        sources, _ = CountingBackend.c_args[0]
        self.assertTrue(any(s.endswith("_shared/drv.c") for s in sources), sources)

    def test_without_c_cases_no_c_args(self):
        import shutil

        shutil.rmtree(self.root / "c_cases")
        shutil.rmtree(self.root / "tests" / "demo" / "c")
        self.build()
        files_f = (self.root / "build" / "demo" / "default" / "files.f").read_text()
        self.assertNotIn("dvstack_c_ctrl", files_f)
        self.assertEqual(CountingBackend.c_args, [])

    def test_c_source_change_triggers_rebuild(self):
        self.build()
        self.build()
        self.assertEqual(len(CountingBackend.builds), 1)
        header = self.root / "c_cases" / "demo" / "common" / "regs.h"
        header.parent.mkdir()
        header.write_text("#define DEPTH 8\n")
        self.build()
        self.assertEqual(len(CountingBackend.builds), 2)
        header.write_text("#define DEPTH 16\n")
        self.build()
        self.assertEqual(len(CountingBackend.builds), 3)


if __name__ == "__main__":
    unittest.main()
