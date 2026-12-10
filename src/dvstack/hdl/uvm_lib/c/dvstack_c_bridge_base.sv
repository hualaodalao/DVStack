// C 驱动桥：C 测试在独立线程里跑，本组件每拍轮询请求，用用户 hook 完成耗时的总线事务。
// env 创建后直接赋 cfg；case 名 kind 段是 c 时，入口取 {cfg.test_id}_main。
class dvstack_c_bridge_base extends uvm_component;
  `uvm_component_utils(dvstack_c_bridge_base)

  dvstack_cfg_base cfg;      // 由 env 在创建后直接赋值
  string entry = "";

  function new(string name = "c_bridge", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (cfg != null && dvstack_metrics::is_c_case(cfg.test_id)) entry = {cfg.test_id, "_main"};
  endfunction

  task run_phase(uvm_phase phase);
    dvstack_c_ctrl_base ctrl;
    if (entry == "") return;
    phase.raise_objection(this, "dvstack_c_bridge_base");
    wait (dvstack_c_ctrl_base::get() != null);
    ctrl = dvstack_c_ctrl_base::get();
    wait_ready();
    ctrl.start(entry);
    forever begin
      wait_tick();
      poll_once(ctrl);
      if (ctrl.finished() != 0) break;
    end
    dvstack_metrics::set_c_status(ctrl.status());
    `uvm_info("DVSTACK", $sformatf("c bridge: entry=%s rc=%0d status=%0d",
                                   entry, ctrl.rc(), ctrl.status()), UVM_LOW)
    phase.drop_objection(this, "dvstack_c_bridge_base");
  endtask

  protected task poll_once(dvstack_c_ctrl_base ctrl);
    int kind;
    int unsigned addr, data, rdata;
    kind = ctrl.poll(addr, data);
    if (kind == 1) begin
      c_write32(addr, data);
      ctrl.done(0);
    end else if (kind == 2) begin
      c_read32(addr, rdata);
      ctrl.done(rdata);
    end
  endtask

  // 用户 hook：启动 C 线程前的等待（复位释放等）；默认不等
  virtual task wait_ready();
  endtask

  // 用户 hook：一拍的长度
  virtual task wait_tick();
    #1;
  endtask

  // 用户 hook：按自己的总线时序完成一次写
  virtual task c_write32(int unsigned addr, int unsigned data);
  endtask

  // 用户 hook：按自己的总线时序完成一次读
  virtual task c_read32(int unsigned addr, output int unsigned data);
  endtask
endclass
