// 三方 VIP 接入：把 VIP 事务转成 dvstack 事务后送 dvstack analysis 端口；用户只实现 convert()
class dvstack_vip_adapter #(type VIP_TXN = uvm_sequence_item, type DV_TXN = uvm_sequence_item) extends uvm_subscriber #(VIP_TXN);
  `uvm_component_utils(dvstack_vip_adapter #(VIP_TXN,DV_TXN))

  uvm_analysis_port #(DV_TXN) ap;

  function new(string name = "vip_adapter", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    ap = new("ap", this);
  endfunction

  function void write(VIP_TXN v);
    DV_TXN d;
    d = convert(v);
    if (d != null) ap.write(d);
  endfunction

  // 用户 hook：返回 null 表示该 VIP 事务不入 scoreboard/coverage
  virtual function DV_TXN convert(VIP_TXN v);
    return null;
  endfunction
endclass
