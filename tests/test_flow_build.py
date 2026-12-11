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
from dvstack.flow.toolchain import load_toolchain
from flowutil import make_repo

LOCK = '[[design]]\nname = "demo"\nlocal = true\npath = "design"\n'


class FakeBackend(Backend):
    name = "fake"

    def uvm_lines(self, root, lock):
        return []

    def param_args(self, params):
        return []

    def build_cmd(self, build_dir, files_f, top, params):
        out = self.binary(build_dir, top)
        return ["sh", "-c", f"printf '#!/bin/sh\\necho fake\\n' > {out} && chmod +x {out}"]

    def binary(self, build_dir, top):
        return build_dir / "fake_sim"

    def wave_file(self, run_dir):
        return run_dir / "trace.vcd"

    def wave_source(self, top):
        return f"module dvstack_wave_dump; // {top}\nendmodule\n"


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="fake")
        (self.root / "dv.lock").write_text(LOCK)
        self.project = load_project(self.root)
        backends_mod.BACKENDS["fake"] = FakeBackend
        self.addCleanup(backends_mod.BACKENDS.pop, "fake", None)
        patcher = mock.patch("dvstack.flow.build.verify", return_value="")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_writes_files_f_and_binary(self):
        binary = build(self.root, self.project, "demo", "default")
        self.assertTrue(binary.is_file())
        text = (self.root / "build" / "demo" / "default" / "files.f").read_text()
        self.assertIn("# uvm_lib", text)
        self.assertIn("# tests", text)
        self.assertIn(str((self.root / "design" / "rtl" / "demo_dut.sv").resolve()), text)

    def test_incremental(self):
        import subprocess

        real_run = subprocess.run
        calls = []

        def spy(*a, **kw):
            calls.append(a)
            return real_run(*a, **kw)

        build(self.root, self.project, "demo", "default")
        stamp = (self.root / "build" / "demo" / "default" / ".build_stamp").read_text()
        with mock.patch("dvstack.flow.build.subprocess.run", side_effect=spy):
            build(self.root, self.project, "demo", "default")
            self.assertEqual(calls, [])
            pkg = self.root / "tb" / "demo" / "env" / "demo_pkg.sv"
            pkg.write_text(pkg.read_text() + "\n// touched\n")
            build(self.root, self.project, "demo", "default")
            self.assertEqual(len(calls), 1)
        self.assertNotEqual(stamp,
                            (self.root / "build" / "demo" / "default" / ".build_stamp").read_text())

    def test_included_file_change_triggers_rebuild(self):
        import subprocess

        real_run = subprocess.run
        calls = []

        def spy(*a, **kw):
            calls.append(a)
            return real_run(*a, **kw)

        build(self.root, self.project, "demo", "default")
        inc = self.root / "tb" / "demo" / "env" / "extra.svh"
        inc.write_text("// included, not listed in the filelist\n")
        with mock.patch("dvstack.flow.build.subprocess.run", side_effect=spy):
            build(self.root, self.project, "demo", "default")
        self.assertEqual(len(calls), 1)

    def test_exit_module_written_and_listed(self):
        class ExitBackend(FakeBackend):
            def exit_source(self, top, cov=False):
                return f"module dvstack_exit; // {top}\nendmodule\n"

        backends_mod.BACKENDS["fake"] = ExitBackend
        self.addCleanup(backends_mod.BACKENDS.__setitem__, "fake", FakeBackend)
        build(self.root, self.project, "demo", "default")
        bd = self.root / "build" / "demo" / "default"
        self.assertIn("dvstack_exit", (bd / "dvstack_exit.sv").read_text())
        self.assertIn(str(bd / "dvstack_exit.sv"), (bd / "files.f").read_text())

    def test_lint_error_blocks_build(self):
        pkg = self.root / "tb" / "demo" / "env" / "demo_pkg.sv"
        pkg.write_text(pkg.read_text().replace("endpackage", '  initial $finish;\nendpackage'))
        with self.assertRaises(FlowError) as ctx:
            build(self.root, self.project, "demo", "default")
        self.assertIn("lint failed", str(ctx.exception))

    def test_define_conflict_blocks_build(self):
        fl = self.root / "design" / "filelists" / "demo.dv.f"
        fl.write_text("+define+SIM=1\nrtl/demo_dut.sv\n")
        cfgs = self.root / "tb" / "demo" / "configs"
        cfgs.mkdir()
        (cfgs / "cfg_a.yaml").write_text("name: cfg_a\ndefines: {SIM: 2}\n")
        with self.assertRaises(FlowError) as ctx:
            build(self.root, self.project, "demo", "cfg_a")
        self.assertIn("define SIM", str(ctx.exception))

    def test_no_hdl_backdoor_define_by_backend(self):
        build(self.root, self.project, "demo", "default")
        text = (self.root / "build" / "demo" / "default" / "files.f").read_text()
        self.assertIn("+define+DVSTACK_NO_HDL_BACKDOOR", text)

        class BackdoorBackend(FakeBackend):
            hdl_backdoor_supported = True

        backends_mod.BACKENDS["fake"] = BackdoorBackend
        self.addCleanup(backends_mod.BACKENDS.__setitem__, "fake", FakeBackend)
        build(self.root, self.project, "demo", "default")
        text = (self.root / "build" / "demo" / "default" / "files.f").read_text()
        self.assertNotIn("+define+DVSTACK_NO_HDL_BACKDOOR", text)


class BackendCmdTest(unittest.TestCase):
    def test_verilator_commands(self):
        b = VerilatorBackend(load_toolchain())
        cmd = b.build_cmd(Path("/b"), Path("/b/files.f"), "demo_top", {"DEPTH": 8})
        self.assertEqual(cmd[:2], ["verilator", "--binary"])
        self.assertIn("--assert", cmd)
        self.assertIn("--top-module", cmd)
        self.assertIn("demo_top", cmd)
        self.assertIn("-GDEPTH=8", cmd)
        self.assertEqual(b.binary(Path("/b"), "demo_top"), Path("/b/obj_dir/Vdemo_top"))
        self.assertEqual(b.run_cmd(Path("/b/sim"), ["+A=1"]), ["/b/sim", "+A=1"])
        self.assertIn("bind demo_top", b.wave_source("demo_top"))
        self.assertEqual(b.wave_file(Path("/r")), Path("/r/trace.vcd"))

    def test_verilator_uvm_lines(self):
        root = Path(tempfile.mkdtemp())
        src = root / ".tools" / "verilator-uvm" / "src"
        src.mkdir(parents=True)
        (src / "uvm_pkg.sv").write_text("package uvm_pkg; endpackage\n")
        b = VerilatorBackend(load_toolchain())
        lines = b.uvm_lines(root, {"uvm": {"path": ".tools/verilator-uvm"}})
        self.assertEqual(lines[0], "+define+UVM_NO_DPI")
        self.assertTrue(lines[-1].endswith("uvm_pkg.sv"))
        with self.assertRaises(FlowError):
            b.uvm_lines(root, {})

    def test_vcs_commands(self):
        b = VcsBackend(load_toolchain())
        cmd = b.build_cmd(Path("/b"), Path("/b/files.f"), "demo_top", {"DEPTH": 8})
        self.assertEqual(cmd[0], "vcs")
        self.assertIn("-ntb_opts", cmd)
        self.assertIn("uvm-1.2", cmd)
        self.assertIn("-pvalue+DEPTH=8", cmd)
        self.assertEqual(b.binary(Path("/b"), "demo_top"), Path("/b/simv"))
        self.assertEqual(b.uvm_lines(Path("/r"), {}), [])
        self.assertEqual(b.wave_file(Path("/r")), Path("/r/trace.fsdb"))
        self.assertIn("$fsdbDumpvars", b.wave_source("demo_top"))
        self.assertEqual(b.exit_source("demo_top"), "")

    def test_verilator_exit_source(self):
        src = VerilatorBackend(load_toolchain()).exit_source("demo_top")
        self.assertIn("final", src)
        self.assertIn("_exit", src)
        self.assertIn("bind demo_top", src)


if __name__ == "__main__":
    unittest.main()
