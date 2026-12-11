// DvStack UVM 强约束骨架：流程在基类固化，用户只实现 hook。规范见 docs/framework_spec.md §6
package dvstack_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  `include "dvstack_plusargs.sv"
  `include "dvstack_metrics.sv"
  `include "dvstack_cfg_base.sv"
  `include "dvstack_virtual_sequencer.sv"
  `include "dvstack_base_sequence.sv"
  `include "dvstack_base_env.sv"
  `include "dvstack_base_test.sv"
  `include "dvstack_sequencer.sv"
  `include "dvstack_driver_base.sv"
  `include "dvstack_monitor_base.sv"
  `include "dvstack_agent_base.sv"
  `include "dvstack_scoreboard_base.sv"
  `include "dvstack_checker_base.sv"
  `include "dvstack_coverage_base.sv"
  `include "dvstack_vip_adapter.sv"
  `include "dvstack_ral_base.sv"
  `include "dvstack_reg_adapter_base.sv"
  `include "dvstack_c_ctrl_base.sv"
  `include "dvstack_c_bridge_base.sv"
endpackage

