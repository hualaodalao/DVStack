// TP-socdemo-01.01 c：两级描述符链。激励与自检都在 C 侧，SV 侧全部被动观测。
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import socdemo_pkg::*;

class socdemo_tp01_01_c_01 extends dvstack_base_test;
  `uvm_component_utils(socdemo_tp01_01_c_01)

  function new(string name = "socdemo_tp01_01_c_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function dvstack_cfg_base create_cfg();
    return socdemo_cfg::type_id::create("cfg");
  endfunction

  virtual function void set_config();
    cfg.is_active = 0;
  endfunction

  virtual function void build_env();
    socdemo_env denv;
    virtual dvstack_vip_apb_if apb_vif;
    virtual socdemo_mem_if     mem_cpu_vif;
    virtual socdemo_mem_if     mem_dma_vif;
    virtual socdemo_irq_if     irq_vif;
    if (!uvm_config_db #(virtual dvstack_vip_apb_if)::get(this, "", "apb_vif", apb_vif))
      `uvm_fatal("SOCDEMO", "no apb_vif")
    if (!uvm_config_db #(virtual socdemo_mem_if)::get(this, "", "mem_cpu_vif", mem_cpu_vif))
      `uvm_fatal("SOCDEMO", "no mem_cpu_vif")
    if (!uvm_config_db #(virtual socdemo_mem_if)::get(this, "", "mem_dma_vif", mem_dma_vif))
      `uvm_fatal("SOCDEMO", "no mem_dma_vif")
    if (!uvm_config_db #(virtual socdemo_irq_if)::get(this, "", "irq_vif", irq_vif))
      `uvm_fatal("SOCDEMO", "no irq_vif")
    denv = socdemo_env::type_id::create("env", this);
    denv.apb_vif     = apb_vif;
    denv.mem_cpu_vif = mem_cpu_vif;
    denv.mem_dma_vif = mem_dma_vif;
    denv.irq_vif     = irq_vif;
    denv.cr_vif      = clk_rst_vif;
    env = denv;
  endfunction

  virtual task run_test_sequence(uvm_phase phase);
    socdemo_env denv;
    socdemo_cfg dcfg;
    int unsigned n = 0;
    if (!$cast(denv, env)) `uvm_fatal("SOCDEMO", "env is not socdemo_env")
    if (!$cast(dcfg, cfg)) `uvm_fatal("SOCDEMO", "cfg is not socdemo_cfg")
    // 桥把 c_status 从 NONE 改成 C 侧回报值，才说明 C 线程已经结束
    while (dvstack_metrics::c_status == dvstack_metrics::C_STATUS_NONE) begin
      @(posedge denv.cr_vif.clk);
      n++;
      if (n > dcfg.wait_cycles) begin
        `uvm_error("SOCDEMO", "c bridge never finished")
        return;
      end
    end
    // 留几拍让最后一拍的观测进检查器，再做收尾一致性检查
    repeat (4) @(posedge denv.cr_vif.clk);
    denv.chk.final_check();
  endtask
endclass
