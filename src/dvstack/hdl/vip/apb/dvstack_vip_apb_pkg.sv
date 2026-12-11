// APB3 VIP：只依赖 uvm_pkg，接入靠 tb 侧的 dvstack_vip_adapter
package dvstack_vip_apb_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  class apb_txn extends uvm_sequence_item;
    rand bit        write;
    rand bit [31:0] addr;
    rand bit [31:0] wdata;
    bit [31:0]      rdata;    // access 握手后由 driver 写回
    bit             slverr;   // 同上
    `uvm_object_utils(apb_txn)

    function new(string name = "apb_txn");
      super.new(name);
    endfunction

    function string convert2string();
      return $sformatf("write=%0b addr=0x%08h wdata=0x%08h rdata=0x%08h slverr=%0b",
                       write, addr, wdata, rdata, slverr);
    endfunction
  endclass

  class apb_sequencer extends uvm_sequencer #(apb_txn);
    `uvm_component_utils(apb_sequencer)

    function new(string name = "sqr", uvm_component parent = null);
      super.new(name, parent);
    endfunction
  endclass

  class apb_driver extends uvm_driver #(apb_txn);
    `uvm_component_utils(apb_driver)
    virtual dvstack_vip_apb_if vif;   // 由 agent 在创建后直接赋值

    function new(string name = "drv", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual task run_phase(uvm_phase phase);
      vif.psel    <= 1'b0;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b0;
      vif.paddr   <= '0;
      vif.pwdata  <= '0;
      forever begin
        apb_txn t;
        seq_item_port.get_next_item(t);
        drive(t);
        seq_item_port.item_done();
      end
    endtask

    // negedge 置 setup 相，下一个 negedge 进 access 相；响应写回 req，寄存器模型 frontdoor 读的是同一个 item
    virtual task drive(apb_txn t);
      @(negedge vif.clk);
      vif.psel    <= 1'b1;
      vif.penable <= 1'b0;
      vif.pwrite  <= t.write;
      vif.paddr   <= t.addr;
      vif.pwdata  <= t.wdata;
      @(negedge vif.clk);
      vif.penable <= 1'b1;
      do @(posedge vif.clk); while (vif.pready !== 1'b1);
      t.rdata  = vif.prdata;
      t.slverr = vif.pslverr;
      @(negedge vif.clk);
      vif.psel    <= 1'b0;
      vif.penable <= 1'b0;
      vif.pwrite  <= 1'b0;
    endtask
  endclass

  class apb_monitor extends uvm_monitor;
    `uvm_component_utils(apb_monitor)
    virtual dvstack_vip_apb_if vif;
    uvm_analysis_port #(apb_txn) ap;

    function new(string name = "mon", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
      ap = new("ap", this);
    endfunction

    virtual task run_phase(uvm_phase phase);
      forever begin
        apb_txn t;
        @(posedge vif.clk);
        if (vif.psel === 1'b1 && vif.penable === 1'b1 && vif.pready === 1'b1) begin
          t = apb_txn::type_id::create("t");
          t.write  = vif.pwrite;
          t.addr   = vif.paddr;
          t.wdata  = vif.pwdata;
          t.rdata  = vif.prdata;
          t.slverr = vif.pslverr;
          ap.write(t);
        end
      end
    endtask
  endclass

  // active 字段由 env 直接赋值；passive 时只有 monitor，没有 sequencer/driver
  class apb_agent extends uvm_agent;
    `uvm_component_utils(apb_agent)
    virtual dvstack_vip_apb_if vif;
    bit           active = 1'b1;
    apb_sequencer sqr;
    apb_driver    drv;
    apb_monitor   mon;

    function new(string name = "apb_agent", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
      mon = apb_monitor::type_id::create("mon", this);
      mon.vif = vif;
      if (active) begin
        sqr = apb_sequencer::type_id::create("sqr", this);
        drv = apb_driver::type_id::create("drv", this);
        drv.vif = vif;
      end
    endfunction

    virtual function void connect_phase(uvm_phase phase);
      if (active) drv.seq_item_port.connect(sqr.seq_item_export);
    endfunction
  endclass
endpackage
