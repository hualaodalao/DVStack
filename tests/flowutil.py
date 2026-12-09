from pathlib import Path

TOP_TMPL = """module {dut}_top;
  import uvm_pkg::*;
  import dvstack_pkg::*;
  initial run_test();
endmodule
"""

PKG_TMPL = """package {dut}_pkg;
  import uvm_pkg::*;
  import dvstack_pkg::*;
  class {dut}_cfg extends dvstack_cfg_base;
    `uvm_object_utils({dut}_cfg)
    function new(string name = "{dut}_cfg");
      super.new(name);
    endfunction
  endclass
  class {dut}_env extends dvstack_base_env;
    `uvm_component_utils({dut}_env)
    function new(string name = "env", uvm_component parent = null);
      super.new(name, parent);
    endfunction
  endclass
endpackage
"""

TEST_TMPL = """import uvm_pkg::*;
import dvstack_pkg::*;
import {dut}_pkg::*;

class {case} extends dvstack_base_test;
  `uvm_component_utils({case})
  function new(string name = "{case}", uvm_component parent = null);
    super.new(name, parent);
  endfunction
endclass
"""


def make_repo(root: Path, dut: str = "demo", sim: str = "vcs", design: bool = True) -> Path:
    """最小 user repo：dv.toml + design 契约 + tb filelist + 一个 directed case。"""
    root.mkdir(parents=True, exist_ok=True)
    (root / "dv.toml").write_text(
        '[project]\n'
        f'name = "{dut}_dv"\n'
        f'duts = ["{dut}"]\n'
        f'sim = "{sim}"\n'
        '\n[components]\nload = []\n'
        + (f'\n[[design]]\nname = "{dut}"\npath = "design"\n' if design else "")
    )
    tb = root / "tb" / dut
    (tb / "top").mkdir(parents=True, exist_ok=True)
    (tb / "env").mkdir(parents=True, exist_ok=True)
    (tb / "top" / f"{dut}_top.sv").write_text(TOP_TMPL.format(dut=dut))
    (tb / "env" / f"{dut}_pkg.sv").write_text(PKG_TMPL.format(dut=dut))
    (tb / f"{dut}_tb.f").write_text(
        f"+incdir+top\n+incdir+env\ntop/{dut}_top.sv\nenv/{dut}_pkg.sv\n"
    )
    tests = root / "tests" / dut / "directed"
    tests.mkdir(parents=True, exist_ok=True)
    case = f"{dut}_tp01_01_dir_01"
    (tests / f"{case}.sv").write_text(TEST_TMPL.format(dut=dut, case=case))
    if design:
        d = root / "design"
        (d / "filelists").mkdir(parents=True, exist_ok=True)
        (d / "rtl").mkdir(parents=True, exist_ok=True)
        (d / "rtl" / f"{dut}_dut.sv").write_text(f"module {dut}_dut; endmodule\n")
        (d / "filelists" / f"{dut}.dv.f").write_text(f"rtl/{dut}_dut.sv\n")
    return root
