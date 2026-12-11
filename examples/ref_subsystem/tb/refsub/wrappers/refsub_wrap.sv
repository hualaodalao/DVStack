// refsub wrapper：把 design 的平铺端口映射到两个接口；只做端口映射，不写行为逻辑。
// 端口映射表（逐行核对）：
//   DUT 端口    方向  位宽          接口信号
//   clk        in    1            clk_rst_if.clk
//   rst_n      in    1            clk_rst_if.rst_n
//   paddr      in    [AW-1:0]     apb_if.paddr
//   psel       in    1            apb_if.psel
//   penable    in    1            apb_if.penable
//   pwrite     in    1            apb_if.pwrite
//   pwdata     in    [DW-1:0]     apb_if.pwdata
//   prdata     out   [DW-1:0]     apb_if.prdata
//   pready     out   1            apb_if.pready
//   pslverr    out   1            apb_if.pslverr
//   awid       in    [IDW-1:0]    axi_if.awid
//   awaddr     in    [AXAW-1:0]   axi_if.awaddr
//   awlen      in    [7:0]        axi_if.awlen
//   awsize     in    [2:0]        axi_if.awsize
//   awburst    in    [1:0]        axi_if.awburst
//   awvalid    in    1            axi_if.awvalid
//   awready    out   1            axi_if.awready
//   wdata      in    [DW-1:0]     axi_if.wdata
//   wstrb      in    [DW/8-1:0]   axi_if.wstrb
//   wlast      in    1            axi_if.wlast
//   wvalid     in    1            axi_if.wvalid
//   wready     out   1            axi_if.wready
//   bid        out   [IDW-1:0]    axi_if.bid
//   bresp      out   [1:0]        axi_if.bresp
//   bvalid     out   1            axi_if.bvalid
//   bready     in    1            axi_if.bready
//   arid       in    [IDW-1:0]    axi_if.arid
//   araddr     in    [AXAW-1:0]   axi_if.araddr
//   arlen      in    [7:0]        axi_if.arlen
//   arsize     in    [2:0]        axi_if.arsize
//   arburst    in    [1:0]        axi_if.arburst
//   arvalid    in    1            axi_if.arvalid
//   arready    out   1            axi_if.arready
//   rid        out   [IDW-1:0]    axi_if.rid
//   rdata      out   [DW-1:0]     axi_if.rdata
//   rresp      out   [1:0]        axi_if.rresp
//   rlast      out   1            axi_if.rlast
//   rvalid     out   1            axi_if.rvalid
//   rready     in    1            axi_if.rready
// 接口位宽按默认参数写死；改 AW / DW / IDW / AXAW 时要同步改两个 interface。
// fifo_full / fifo_empty / fifo_count / flush 是 DUT 内部信号，末尾用层次引用引到 axi_if 作观测探针。
module refsub_wrap #(
  parameter int AW      = 8,
  parameter int DW      = 32,
  parameter int DEPTH   = 8,
  parameter int MAX_LEN = 8,
  parameter int IDW     = 2,
  parameter int MAX_OUT = 4,
  parameter int AXAW    = 8
) (
  dvstack_clk_rst_if clk_rst_if,
  refsub_apb_if      apb_if,
  refsub_axi_if      axi_if
);
  refsub_subsys #(
    .AW     (AW),
    .DW     (DW),
    .DEPTH  (DEPTH),
    .MAX_LEN(MAX_LEN),
    .IDW    (IDW),
    .MAX_OUT(MAX_OUT),
    .AXAW   (AXAW)
  ) u_dut (
    .clk     (clk_rst_if.clk),
    .rst_n   (clk_rst_if.rst_n),
    .paddr   (apb_if.paddr),
    .psel    (apb_if.psel),
    .penable (apb_if.penable),
    .pwrite  (apb_if.pwrite),
    .pwdata  (apb_if.pwdata),
    .prdata  (apb_if.prdata),
    .pready  (apb_if.pready),
    .pslverr (apb_if.pslverr),
    .awid    (axi_if.awid),
    .awaddr  (axi_if.awaddr),
    .awlen   (axi_if.awlen),
    .awsize  (axi_if.awsize),
    .awburst (axi_if.awburst),
    .awvalid (axi_if.awvalid),
    .awready (axi_if.awready),
    .wdata   (axi_if.wdata),
    .wstrb   (axi_if.wstrb),
    .wlast   (axi_if.wlast),
    .wvalid  (axi_if.wvalid),
    .wready  (axi_if.wready),
    .bid     (axi_if.bid),
    .bresp   (axi_if.bresp),
    .bvalid  (axi_if.bvalid),
    .bready  (axi_if.bready),
    .arid    (axi_if.arid),
    .araddr  (axi_if.araddr),
    .arlen   (axi_if.arlen),
    .arsize  (axi_if.arsize),
    .arburst (axi_if.arburst),
    .arvalid (axi_if.arvalid),
    .arready (axi_if.arready),
    .rid     (axi_if.rid),
    .rdata   (axi_if.rdata),
    .rresp   (axi_if.rresp),
    .rlast   (axi_if.rlast),
    .rvalid  (axi_if.rvalid),
    .rready  (axi_if.rready)
  );

  // 状态探针：只给 coverage / 调试采样，scoreboard 的期望值全部来自影子模型
  assign axi_if.fifo_full  = u_dut.fifo_full;
  assign axi_if.fifo_empty = u_dut.fifo_empty;
  assign axi_if.fifo_count = u_dut.fifo_count;
  assign axi_if.flush      = u_dut.flush;
endmodule
