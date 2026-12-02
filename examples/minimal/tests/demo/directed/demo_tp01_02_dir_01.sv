// negative case：driver 故意写错值，验证 scoreboard mismatch → DV_RESULT STATUS=FAIL 且退出码非 0
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import demo_pkg::*;

class demo_tp01_02_dir_01 extends demo_tp01_01_dir_01;
  `uvm_component_utils(demo_tp01_02_dir_01)

  function new(string name = "demo_tp01_02_dir_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function void set_config();
    demo_cfg dcfg;
    if (!$cast(dcfg, cfg)) `uvm_fatal("DEMO", "cfg is not demo_cfg")
    dcfg.inject_error = 1;
  endfunction
endclass
