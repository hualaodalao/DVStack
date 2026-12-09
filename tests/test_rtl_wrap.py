import re
import unittest
from importlib.resources import files
from pathlib import Path
from string import Template

from dvstack.flow.backends.verilator import VerilatorBackend
from dvstack.flow.toolchain import load_toolchain

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "minimal"
COMMENT_RE = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)


def render(name: str, dut: str) -> str:
    return Template(files("dvstack").joinpath(f"hdl/rtl_wrap/{name}").read_text()).substitute(dut=dut)


def code_of(text: str) -> str:
    return COMMENT_RE.sub("", text)


class RtlWrapTemplateTest(unittest.TestCase):
    def test_wrap_template(self):
        src = render("wrap.sv.tmpl", "demo")
        self.assertIn("module demo_wrap #(", src)
        self.assertIn("demo_if", src)
        self.assertIn("endmodule", src)
        self.assertNotIn("${dut}", src)

    def test_wrap_template_is_structural_only(self):
        code = code_of(render("wrap.sv.tmpl", "demo"))
        for banned in ("always", "initial", "class", "$value$plusargs", "$finish", "$fatal"):
            self.assertNotIn(banned, code)

    def test_bind_template(self):
        src = render("bind.sv.tmpl", "demo")
        self.assertIn("module demo_sva", src)
        self.assertIn("bind demo_dut demo_sva u_demo_sva", src)
        self.assertIn("assert (", code_of(src))
        for banned in ("$finish", "$fatal", "$value$plusargs"):
            self.assertNotIn(banned, code_of(src))

    def test_readme_points_to_single_if_template(self):
        readme = files("dvstack").joinpath("hdl/rtl_wrap/README.md").read_text()
        self.assertIn("templates/tb/if.sv.tmpl", readme)
        self.assertIn("docs/design_onboarding.md", readme)


class ExampleWrapTest(unittest.TestCase):
    def test_tb_filelist_order(self):
        lines = [ln.split("//")[0].strip() for ln in (EXAMPLE / "tb/demo/demo_tb.f").read_text().splitlines()]
        self.assertEqual([ln for ln in lines if ln.endswith(".sv")],
                         ["top/demo_if.sv", "wrappers/demo_wrap.sv", "env/demo_pkg.sv",
                          "top/demo_top.sv", "top/demo_sva_bind.sv"])

    def test_top_instantiates_wrapper_not_dut(self):
        top = code_of((EXAMPLE / "tb/demo/top/demo_top.sv").read_text())
        self.assertIn("demo_wrap #(", top)
        self.assertNotIn("demo_reg_slave", top)

    def test_wrapper_maps_dut_ports(self):
        wrap = (EXAMPLE / "tb/demo/wrappers/demo_wrap.sv").read_text()
        self.assertIn("demo_reg_slave #(", wrap)
        for port in (".clk", ".rst_n", ".wr", ".addr", ".wdata", ".rdata"):
            self.assertIn(port, wrap)

    def test_param_chain_declared(self):
        top = (EXAMPLE / "tb/demo/top/demo_top.sv").read_text()
        self.assertIn("parameter int DEPTH = 8", top)
        self.assertIn("DEPTH: 4", (EXAMPLE / "tb/demo/configs/cfg_narrow.yaml").read_text())

    def test_bind_targets_dut(self):
        bind = (EXAMPLE / "tb/demo/top/demo_sva_bind.sv").read_text()
        self.assertIn("bind demo_reg_slave demo_sva", bind)


class VerilatorAssertTest(unittest.TestCase):
    def test_build_cmd_enables_assertions(self):
        cmd = VerilatorBackend(load_toolchain()).build_cmd(Path("/b"), Path("/b/files.f"), "demo_top", {})
        self.assertIn("--assert", cmd)


if __name__ == "__main__":
    unittest.main()
