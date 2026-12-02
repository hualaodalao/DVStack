// coverage 基类：uvm_subscriber，用户只实现 sample()；covergroup 在子类中声明，命名 cg_<dut>_tp<nn>_<mm>
class dvstack_coverage_base #(type T = uvm_sequence_item) extends uvm_subscriber #(T);
  `uvm_component_utils(dvstack_coverage_base #(T))

  function new(string name = "cov", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void write(T t);
    sample(t);
  endfunction

  // 用户 hook：cg_xxx.sample()
  virtual function void sample(T t);
  endfunction
endclass
