// sequencer：uvm_sequencer 薄封装，便于 lint 识别"经 dvstack agent 起序列"
class dvstack_sequencer #(type REQ = uvm_sequence_item, type RSP = REQ) extends uvm_sequencer #(REQ, RSP);
  `uvm_component_utils(dvstack_sequencer #(REQ,RSP))

  function new(string name = "sqr", uvm_component parent = null);
    super.new(name, parent);
  endfunction
endclass
