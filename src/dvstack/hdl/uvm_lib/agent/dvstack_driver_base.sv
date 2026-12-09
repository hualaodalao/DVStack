// driver 基类：get_next_item → drive_item() → item_done 固化；用户只实现 drive_item()
typedef class dvstack_agent_base;
class dvstack_driver_base #(type REQ = uvm_sequence_item, type RSP = REQ) extends uvm_driver #(REQ, RSP);
  `uvm_component_utils(dvstack_driver_base #(REQ,RSP))

  dvstack_cfg_base cfg;

  function new(string name = "drv", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    dvstack_agent_base #(REQ, RSP) a;
    if (!$cast(a, get_parent()) || a.cfg == null) `uvm_fatal("DVSTACK", "driver must be created by a dvstack_agent_base")
    cfg = a.cfg;
    build_extra();
  endfunction

  task run_phase(uvm_phase phase);
    forever begin
      seq_item_port.get_next_item(req);
      drive_item(req);
      seq_item_port.item_done();
    end
  endtask

  // 用户 hook：建 analysis port、取 cfg 派生类型等 build 期初始化，不覆盖 phase
  virtual function void build_extra();
  endfunction

  // 用户 hook：把一个 item 驱动到接口（可消耗时间）
  virtual task drive_item(REQ item);
    `uvm_info("DVSTACK", "dvstack_driver_base: override drive_item()", UVM_LOW)
  endtask
endclass
