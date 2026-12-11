// 检查器基类：只有实际侧（被动观测），没有期望队列；用户只实现 check() / item_str()
// 用于激励不经过 UVM 序列的场景（如 SoC 层软件驱动）：期望由 checker 内部模型推演，不经 exp_imp 登记
`uvm_analysis_imp_decl(_chk)

class dvstack_checker_base #(type T = uvm_sequence_item) extends uvm_scoreboard;
  `uvm_component_utils(dvstack_checker_base #(T))

  typedef dvstack_checker_base #(T) chk_t;
  typedef uvm_analysis_imp_chk #(T, chk_t) act_imp_t;
  act_imp_t act_imp;

  int unsigned n_checked = 0;
  int unsigned n_failed  = 0;

  function new(string name = "checker", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    act_imp = new("act_imp", this);
  endfunction

  // 宏后缀决定入口名：uvm_analysis_imp_chk 调 write_chk
  function void write_chk(T t);
    n_checked++;
    dvstack_metrics::inc_compared();
    if (!check(t)) begin
      n_failed++;
      dvstack_metrics::inc_mismatch("CHECK");
      `uvm_error("DVSTACK", $sformatf("check failed: %s", item_str(t)))
    end
  endfunction

  // 用户 hook：返回 1 表示这次观测与模型推演的期望一致
  virtual function bit check(T t);
    return 1;
  endfunction

  virtual function string item_str(T t);
    return "<override item_str>";
  endfunction

  function void report_phase(uvm_phase phase);
    `uvm_info("DVSTACK", $sformatf("checker: checked=%0d failed=%0d", n_checked, n_failed), UVM_LOW)
  endfunction
endclass
