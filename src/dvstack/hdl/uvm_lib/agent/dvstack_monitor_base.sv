// monitor 基类：forever observe() → ap.write() 固化；用户只实现 observe()，返回非 null 事务时发送
typedef class dvstack_agent_base;
class dvstack_monitor_base #(type T = uvm_sequence_item) extends uvm_component;
  `uvm_component_utils(dvstack_monitor_base #(T))

  uvm_analysis_port #(T) ap;
  dvstack_cfg_base cfg;

  function new(string name = "mon", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    dvstack_agent_base #(T, T) a;
    ap = new("ap", this);
    if (!$cast(a, get_parent()) || a.cfg == null) `uvm_fatal("DVSTACK", "monitor must be created by a dvstack_agent_base")
    cfg = a.cfg;
    build_extra();
  endfunction

  task run_phase(uvm_phase phase);
    T t;
    forever begin
      t = null;
      observe(t);
      if (t != null) ap.write(t);
    end
  endtask

  // 用户 hook：建 analysis port、取 cfg 派生类型等 build 期初始化，不覆盖 phase
  virtual function void build_extra();
  endfunction

  // 用户 hook：采样接口，构造一个 T 放入 t（无事务时留 null）；active 与 passive 模式下都运行
  virtual task observe(output T t);
    t = null;
  endtask
endclass
