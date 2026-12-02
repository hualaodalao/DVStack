// env 基类：build/connect 流程固化，用户只实现 create_components() / connect_extra()
class dvstack_base_env extends uvm_env;
  `uvm_component_utils(dvstack_base_env)

  dvstack_virtual_sequencer vseqr;

  function new(string name = "env", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  // cfg 由 dvstack_base_test 在创建 env 后直接赋值：漏传会立即 fatal，不会像 config_db 通配查找那样静默退回默认值
  dvstack_cfg_base cfg;

  function void build_phase(uvm_phase phase);
    if (cfg == null) begin
      `uvm_fatal("DVSTACK", "env has no cfg: test must extend dvstack_base_test (it sets env.cfg)")
    end
    vseqr = dvstack_virtual_sequencer::type_id::create("vseqr", this);
    create_components();
  endfunction

  function void connect_phase(uvm_phase phase);
    connect_extra();
  endfunction

  // 用户 hook：创建 agent / scoreboard / coverage，经 type_id::create(..., this)；
  // 子组件需要的 vif / cfg 在创建后直接赋值（如 agt.vif = vif），不走 config_db
  virtual function void create_components();
  endfunction

  // 用户 hook：连 analysis port → scoreboard / coverage
  virtual function void connect_extra();
  endfunction
endclass
