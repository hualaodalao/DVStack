// agent 基类：monitor 总是创建；cfg.is_active 时创建 sequencer/driver 并连接；用户只实现三个 create_* hook
class dvstack_agent_base #(type REQ = uvm_sequence_item, type RSP = REQ) extends uvm_agent;
  `uvm_component_utils(dvstack_agent_base #(REQ,RSP))

  dvstack_cfg_base cfg;
  dvstack_sequencer #(REQ, RSP) sqr;
  dvstack_driver_base #(REQ, RSP) drv;
  dvstack_monitor_base #(REQ) mon;

  function new(string name = "agent", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    dvstack_base_env e;
    if (!$cast(e, get_parent()) || e.cfg == null) begin
      `uvm_fatal("DVSTACK", "agent has no cfg: create it inside dvstack_base_env::create_components()")
    end
    cfg = e.cfg;
    mon = create_monitor();
    if (cfg.is_active) begin
      sqr = create_sequencer();
      drv = create_driver();
    end
  endfunction

  function void connect_phase(uvm_phase phase);
    if (cfg.is_active) begin
      drv.seq_item_port.connect(sqr.seq_item_export);
    end
  endfunction

  // 用户 hook：返回自己的 monitor / sequencer / driver 子类
  virtual function dvstack_monitor_base #(REQ) create_monitor();
    return dvstack_monitor_base #(REQ)::type_id::create("mon", this);
  endfunction

  virtual function dvstack_sequencer #(REQ, RSP) create_sequencer();
    return dvstack_sequencer #(REQ, RSP)::type_id::create("sqr", this);
  endfunction

  virtual function dvstack_driver_base #(REQ, RSP) create_driver();
    return dvstack_driver_base #(REQ, RSP)::type_id::create("drv", this);
  endfunction
endclass
