// virtual sequencer：所有虚拟序列经 env.vseqr 启动（dv lint 检查"不经 agent sequencer 直起 item 序列"）
class dvstack_virtual_sequencer extends uvm_sequencer #(uvm_sequence_item);
  `uvm_component_utils(dvstack_virtual_sequencer)

  function new(string name = "vseqr", uvm_component parent = null);
    super.new(name, parent);
  endfunction
endclass
