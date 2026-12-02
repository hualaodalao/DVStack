// scoreboard 基类：expected 队列 + actual 即时比对；mismatch 计入 dvstack_metrics，用户只实现 compare()
// 两个 analysis_imp 端口：exp_imp（期望侧）与 act_imp（实际侧），宏须在 package 作用域展开
`uvm_analysis_imp_decl(_exp)
`uvm_analysis_imp_decl(_act)

class dvstack_scoreboard_base #(type T = uvm_sequence_item) extends uvm_scoreboard;
  `uvm_component_utils(dvstack_scoreboard_base #(T))

  typedef dvstack_scoreboard_base #(T) sb_t;
  typedef uvm_analysis_imp_exp #(T, sb_t) exp_imp_t;
  typedef uvm_analysis_imp_act #(T, sb_t) act_imp_t;
  exp_imp_t exp_imp;
  act_imp_t act_imp;

  T exp_q[$];
  int unsigned n_matched = 0;

  function new(string name = "sb", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    exp_imp = new("exp_imp", this);
    act_imp = new("act_imp", this);
  endfunction

  function void write_exp(T t);
    exp_q.push_back(t);
  endfunction

  function void write_act(T t);
    T e;
    if (exp_q.size() == 0) begin
      dvstack_metrics::inc_mismatch("NO_EXP");
      `uvm_error("DVSTACK", $sformatf("actual transaction without expected entry: %s", item_str(t)))
      return;
    end
    e = exp_q.pop_front();
    dvstack_metrics::inc_compared();
    if (compare(e, t)) begin
      n_matched++;
    end else begin
      dvstack_metrics::inc_mismatch("MISMATCH");
      `uvm_error("DVSTACK", $sformatf("mismatch\n  expected: %s\n  actual:   %s", item_str(e), item_str(t)))
    end
  endfunction

  // 用户 hook：返回 1 表示一致
  virtual function bit compare(T expected, T actual);
    return 1;
  endfunction

  virtual function string item_str(T t);
    return "<override item_str>";
  endfunction

  function void report_phase(uvm_phase phase);
    if (exp_q.size() != 0) begin
      dvstack_metrics::inc_mismatch("UNMATCHED_EXP");
      `uvm_error("DVSTACK", $sformatf("%0d expected transaction(s) never observed", exp_q.size()))
    end
    `uvm_info("DVSTACK", $sformatf("scoreboard: matched=%0d pending_exp=%0d", n_matched, exp_q.size()), UVM_LOW)
  endfunction
endclass
