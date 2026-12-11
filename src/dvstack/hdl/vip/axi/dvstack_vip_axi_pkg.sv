// AXI4 VIP：只依赖 uvm_pkg，接入靠 tb 侧的 dvstack_vip_adapter
// master driver 发激励并在事务完成时把结果填回 item；slave responder 是一个内存模型
package dvstack_vip_axi_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  localparam int unsigned NID = 16;

  localparam bit [1:0] BURST_FIXED = 2'b00;
  localparam bit [1:0] BURST_INCR  = 2'b01;
  localparam bit [1:0] BURST_WRAP  = 2'b10;
  localparam bit [1:0] RESP_OKAY   = 2'b00;
  localparam bit [1:0] RESP_SLVERR = 2'b10;

  class axi_txn extends uvm_sequence_item;
    rand bit        is_write;
    rand bit [3:0]  id;
    rand bit [31:0] addr;
    rand bit [7:0]  len;
    rand bit [2:0]  size;
    rand bit [1:0]  burst;
    bit [31:0]      data[$];   // 写：W 拍数据；读：完成后由 driver 填读回数据
    bit [3:0]       strb[$];   // 写：每拍 WSTRB
    bit [1:0]       resp;      // 写：B 响应；读：最后一拍 R 响应
    bit [1:0]       rresp[$];  // 读：每拍响应
    bit             err;       // slave responder 判定该事务出错（越界或 WRAP）
    bit             completed;
    `uvm_object_utils(axi_txn)

    function new(string name = "axi_txn");
      super.new(name);
    endfunction

    function int unsigned n_beats();
      return int'(len) + 1;
    endfunction

    // 按 len 分配每拍数组；写事务随后填 data/strb
    function void alloc_beats();
      data.delete();
      strb.delete();
      rresp.delete();
      for (int i = 0; i < n_beats(); i++) begin
        data.push_back('0);
        strb.push_back(4'hF);
        rresp.push_back(RESP_OKAY);
      end
    endfunction

    task wait_done();
      wait (completed);
    endtask

    function string convert2string();
      return $sformatf("%s id=%0d addr=0x%08h len=%0d size=%0d burst=%0d resp=%0d",
                       is_write ? "WR" : "RD", id, addr, len, size, burst, resp);
    endfunction
  endclass

  class axi_sequencer extends uvm_sequencer #(axi_txn);
    `uvm_component_utils(axi_sequencer)

    function new(string name = "sqr", uvm_component parent = null);
      super.new(name, parent);
    endfunction
  endclass

  // 请求发出后立即 item_done()，响应异步填回 item 并置 completed；序列用 wait_done() 取结果。
  // AW / W / AR 各一个发送线程（W 顺序 = AW 接受顺序），B / R 由一个采样线程按 ID 配对。
  class axi_master_driver extends uvm_driver #(axi_txn);
    `uvm_component_utils(axi_master_driver)
    virtual dvstack_vip_axi_if vif;
    int unsigned max_outstanding = 4;
    uvm_analysis_port #(axi_txn) ap;   // 事务完成时发布

    protected mailbox #(axi_txn) aw_q;
    protected mailbox #(axi_txn) w_q;
    protected mailbox #(axi_txn) ar_q;
    protected axi_txn pend_w[NID][$];
    protected axi_txn pend_r[NID][$];

    function new(string name = "drv", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
      ap   = new("ap", this);
      aw_q = new();
      w_q  = new();
      ar_q = new();
    endfunction

    virtual task run_phase(uvm_phase phase);
      vif.awid    <= '0;
      vif.awaddr  <= '0;
      vif.awlen   <= '0;
      vif.awsize  <= '0;
      vif.awburst <= '0;
      vif.awvalid <= 1'b0;
      vif.wdata   <= '0;
      vif.wstrb   <= '0;
      vif.wlast   <= 1'b0;
      vif.wvalid  <= 1'b0;
      vif.arid    <= '0;
      vif.araddr  <= '0;
      vif.arlen   <= '0;
      vif.arsize  <= '0;
      vif.arburst <= '0;
      vif.arvalid <= 1'b0;
      vif.bready  <= 1'b1;
      vif.rready  <= 1'b1;
      fork
        aw_thread();
        w_thread();
        ar_thread();
        recv_thread();
        main_loop();
      join
    endtask

    function int unsigned pending_count();
      int unsigned n = 0;
      for (int k = 0; k < NID; k++) n += pend_w[k].size() + pend_r[k].size();
      return n;
    endfunction

    // 所有已发出的事务都收齐响应
    task wait_idle();
      while (pending_count() != 0) @(posedge vif.clk);
    endtask

    virtual task main_loop();
      forever begin
        axi_txn t;
        seq_item_port.get_next_item(t);
        // 按拍轮询在途数：wait() 表达式里带函数调用在 Verilator 上会一直卡在当前时刻
        while (pending_count() >= max_outstanding) @(posedge vif.clk);
        issue(t);
        seq_item_port.item_done();
      end
    endtask

    virtual task issue(axi_txn t);
      if (t.is_write) begin
        if (t.data.size() != t.n_beats())
          `uvm_fatal("AXI_VIP", $sformatf("write item needs %0d beats, got %0d", t.n_beats(), t.data.size()))
        pend_w[t.id].push_back(t);
        aw_q.put(t);
      end else begin
        t.data.delete();
        t.rresp.delete();
        pend_r[t.id].push_back(t);
        ar_q.put(t);
      end
    endtask

    task aw_thread();
      axi_txn t;
      bit     have;
      have = 1'b0;
      forever begin
        if (!have) aw_q.get(t);
        @(negedge vif.clk);
        vif.awid    <= t.id;
        vif.awaddr  <= t.addr;
        vif.awlen   <= t.len;
        vif.awsize  <= t.size;
        vif.awburst <= t.burst;
        vif.awvalid <= 1'b1;
        do @(posedge vif.clk); while (vif.awready !== 1'b1);
        w_q.put(t);
        have = aw_q.try_get(t);
        if (!have) begin
          @(negedge vif.clk);
          vif.awvalid <= 1'b0;
        end
      end
    endtask

    task w_thread();
      axi_txn t;
      forever begin
        w_q.get(t);
        for (int i = 0; i < t.data.size(); i++) begin
          @(negedge vif.clk);
          vif.wdata  <= t.data[i];
          vif.wstrb  <= t.strb[i];
          vif.wlast  <= (i == t.data.size() - 1);
          vif.wvalid <= 1'b1;
          do @(posedge vif.clk); while (vif.wready !== 1'b1);
        end
        @(negedge vif.clk);
        vif.wvalid <= 1'b0;
        vif.wlast  <= 1'b0;
      end
    endtask

    task ar_thread();
      axi_txn t;
      bit     have;
      have = 1'b0;
      forever begin
        if (!have) ar_q.get(t);
        @(negedge vif.clk);
        vif.arid    <= t.id;
        vif.araddr  <= t.addr;
        vif.arlen   <= t.len;
        vif.arsize  <= t.size;
        vif.arburst <= t.burst;
        vif.arvalid <= 1'b1;
        do @(posedge vif.clk); while (vif.arready !== 1'b1);
        have = ar_q.try_get(t);
        if (!have) begin
          @(negedge vif.clk);
          vif.arvalid <= 1'b0;
        end
      end
    endtask

    // 每 ID 保序：响应配该 ID 队首事务
    task recv_thread();
      forever begin
        @(posedge vif.clk);
        if (vif.bvalid === 1'b1 && vif.bready === 1'b1) begin
          if (pend_w[vif.bid].size() == 0) begin
            `uvm_error("AXI_VIP", $sformatf("B response for id %0d without a pending write", vif.bid))
          end else begin
            axi_txn t;
            t = pend_w[vif.bid].pop_front();
            t.resp      = vif.bresp;
            t.completed = 1'b1;
            ap.write(t);
          end
        end
        if (vif.rvalid === 1'b1 && vif.rready === 1'b1) begin
          if (pend_r[vif.rid].size() == 0) begin
            `uvm_error("AXI_VIP", $sformatf("R beat for id %0d without a pending read", vif.rid))
          end else begin
            axi_txn t;
            t = pend_r[vif.rid][0];
            t.data.push_back(vif.rdata);
            t.rresp.push_back(vif.rresp);
            if (vif.rlast === 1'b1) begin
              void'(pend_r[vif.rid].pop_front());
              t.resp      = vif.rresp;
              t.completed = 1'b1;
              ap.write(t);
            end
          end
        end
      end
    endtask
  endclass

  // 内存模型：AW/W 配对后回 B，AR 按 burst 读内存回 R；响应按接受顺序发出。
  // 越界地址与 WRAP burst 回 SLVERR 且不改内存。
  class axi_slave_responder extends uvm_component;
    `uvm_component_utils(axi_slave_responder)
    localparam int MEM_WORDS = 16384;

    virtual dvstack_vip_axi_if vif;
    int unsigned resp_latency = 0;             // 收到请求到拉 valid 之间的拍数
    bit [31:0]   mem_base = 32'h0;
    bit [31:0]   mem_size = 32'h0001_0000;
    uvm_analysis_port #(axi_txn) ap;           // 事务完成时发布

    protected bit [31:0] mem[MEM_WORDS];
    protected axi_txn    aw_pend[$];
    protected mailbox #(axi_txn) b_q;
    protected mailbox #(axi_txn) r_q;

    function new(string name = "rsp", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
      ap  = new("ap", this);
      b_q = new();
      r_q = new();
    endfunction

    virtual task run_phase(uvm_phase phase);
      vif.awready <= 1'b1;
      vif.wready  <= 1'b1;
      vif.arready <= 1'b1;
      vif.bid     <= '0;
      vif.bresp   <= RESP_OKAY;
      vif.bvalid  <= 1'b0;
      vif.rid     <= '0;
      vif.rdata   <= '0;
      vif.rresp   <= RESP_OKAY;
      vif.rlast   <= 1'b0;
      vif.rvalid  <= 1'b0;
      fork
        accept_thread();
        b_thread();
        r_thread();
      join
    endtask

    function bit in_range(bit [31:0] addr);
      return (addr >= mem_base) && (addr < (mem_base + mem_size));
    endfunction

    function bit [31:0] beat_addr(bit [31:0] base, bit [1:0] burst, bit [2:0] size, int unsigned idx);
      if (burst == BURST_FIXED) return base;
      return base + (idx << size);
    endfunction

    // backdoor：直接读写内存，测试用它预置数据与校验结果
    function void write_word(bit [31:0] addr, bit [31:0] data, bit [3:0] strb = 4'hF);
      bit [31:0] cur;
      if (!in_range(addr)) return;
      cur = mem[(addr - mem_base) >> 2];
      for (int b = 0; b < 4; b++) if (strb[b]) cur[b*8 +: 8] = data[b*8 +: 8];
      mem[(addr - mem_base) >> 2] = cur;
    endfunction

    function bit [31:0] read_word(bit [31:0] addr);
      if (!in_range(addr)) return '0;
      return mem[(addr - mem_base) >> 2];
    endfunction

    function void fill(bit [31:0] base, int unsigned n, bit [31:0] first);
      for (int i = 0; i < n; i++) write_word(base + (i * 4), first + i);
    endfunction

    task accept_thread();
      forever begin
        @(posedge vif.clk);
        if (vif.awvalid === 1'b1 && vif.awready === 1'b1) begin
          axi_txn t;
          t = axi_txn::type_id::create("wr");
          t.is_write = 1'b1;
          t.id       = vif.awid;
          t.addr     = vif.awaddr;
          t.len      = vif.awlen;
          t.size     = vif.awsize;
          t.burst    = vif.awburst;
          aw_pend.push_back(t);
        end
        if (vif.wvalid === 1'b1 && vif.wready === 1'b1) begin
          if (aw_pend.size() == 0) begin
            `uvm_error("AXI_VIP", "W beat without an accepted AW")
          end else begin
            axi_txn    t;
            bit [31:0] baddr;
            t     = aw_pend[0];
            baddr = beat_addr(t.addr, t.burst, t.size, t.data.size());
            t.data.push_back(vif.wdata);
            t.strb.push_back(vif.wstrb);
            if (!in_range(baddr) || t.burst == BURST_WRAP) t.err = 1'b1;
            else                                           write_word(baddr, vif.wdata, vif.wstrb);
            if (vif.wlast === 1'b1) begin
              void'(aw_pend.pop_front());
              b_q.put(t);
            end
          end
        end
        if (vif.arvalid === 1'b1 && vif.arready === 1'b1) begin
          axi_txn t;
          t = axi_txn::type_id::create("rd");
          t.is_write = 1'b0;
          t.id       = vif.arid;
          t.addr     = vif.araddr;
          t.len      = vif.arlen;
          t.size     = vif.arsize;
          t.burst    = vif.arburst;
          t.err      = (t.burst == BURST_WRAP);
          for (int i = 0; i <= int'(t.len); i++)
            if (!in_range(beat_addr(t.addr, t.burst, t.size, i))) t.err = 1'b1;
          r_q.put(t);
        end
      end
    endtask

    task b_thread();
      axi_txn t;
      forever begin
        b_q.get(t);
        repeat (resp_latency) @(posedge vif.clk);
        @(negedge vif.clk);
        vif.bid    <= t.id;
        vif.bresp  <= t.err ? RESP_SLVERR : RESP_OKAY;
        vif.bvalid <= 1'b1;
        do @(posedge vif.clk); while (vif.bready !== 1'b1);
        @(negedge vif.clk);
        vif.bvalid <= 1'b0;
        t.resp      = t.err ? RESP_SLVERR : RESP_OKAY;
        t.completed = 1'b1;
        ap.write(t);
      end
    endtask

    task r_thread();
      axi_txn t;
      forever begin
        r_q.get(t);
        repeat (resp_latency) @(posedge vif.clk);
        for (int i = 0; i <= int'(t.len); i++) begin
          bit [31:0] d;
          d = t.err ? '0 : read_word(beat_addr(t.addr, t.burst, t.size, i));
          @(negedge vif.clk);
          vif.rid    <= t.id;
          vif.rdata  <= d;
          vif.rresp  <= t.err ? RESP_SLVERR : RESP_OKAY;
          vif.rlast  <= (i == int'(t.len));
          vif.rvalid <= 1'b1;
          do @(posedge vif.clk); while (vif.rready !== 1'b1);
          t.data.push_back(d);
          t.rresp.push_back(t.err ? RESP_SLVERR : RESP_OKAY);
        end
        @(negedge vif.clk);
        vif.rvalid <= 1'b0;
        vif.rlast  <= 1'b0;
        t.resp      = t.err ? RESP_SLVERR : RESP_OKAY;
        t.completed = 1'b1;
        ap.write(t);
      end
    endtask
  endclass

  class axi_master_agent extends uvm_agent;
    `uvm_component_utils(axi_master_agent)
    virtual dvstack_vip_axi_if vif;
    bit           active = 1'b1;
    axi_sequencer sqr;
    axi_master_driver drv;

    function new(string name = "axi_master_agent", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
      if (active) begin
        sqr = axi_sequencer::type_id::create("sqr", this);
        drv = axi_master_driver::type_id::create("drv", this);
        drv.vif = vif;
      end
    endfunction

    virtual function void connect_phase(uvm_phase phase);
      if (active) drv.seq_item_port.connect(sqr.seq_item_export);
    endfunction
  endclass

  class axi_slave_agent extends uvm_agent;
    `uvm_component_utils(axi_slave_agent)
    virtual dvstack_vip_axi_if vif;
    bit                 active = 1'b1;
    axi_slave_responder rsp;

    function new(string name = "axi_slave_agent", uvm_component parent = null);
      super.new(name, parent);
    endfunction

    virtual function void build_phase(uvm_phase phase);
      if (active) begin
        rsp = axi_slave_responder::type_id::create("rsp", this);
        rsp.vif = vif;
      end
    endfunction
  endclass

  // 发一笔并等响应；item 由调用方先填好
  class axi_single_seq extends uvm_sequence #(axi_txn);
    `uvm_object_utils(axi_single_seq)
    axi_txn t;

    function new(string name = "axi_single_seq");
      super.new(name);
    endfunction

    virtual task body();
      if (t == null) `uvm_fatal("AXI_VIP", "axi_single_seq needs a transaction")
      start_item(t);
      finish_item(t);
      t.wait_done();
    endtask
  endclass
endpackage
