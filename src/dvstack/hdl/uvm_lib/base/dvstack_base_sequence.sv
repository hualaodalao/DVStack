// 虚拟序列基类：用户序列只实现 body()；cfg 在 pre_start 从 env 取得
typedef class dvstack_base_env;

class dvstack_base_sequence extends uvm_sequence #(uvm_sequence_item);
  `uvm_object_utils(dvstack_base_sequence)

  dvstack_cfg_base cfg;
  dvstack_base_env env;

  function new(string name = "dvstack_base_sequence");
    super.new(name);
  endfunction

  task pre_start();
    if (!$cast(env, m_sequencer.get_parent())) begin
      `uvm_fatal("DVSTACK", "sequence must start on env.vseqr (parent is not a dvstack_base_env)")
    end
    cfg = env.cfg;
  endtask

  virtual task body();
    `uvm_info("DVSTACK", "dvstack_base_sequence: override body()", UVM_LOW)
  endtask
endclass
