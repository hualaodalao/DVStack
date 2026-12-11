// 参考 subsystem 顶层：APB3 配置通道 + AXI4 数据通道（FIFO）。
module refsub_subsys #(
  parameter int AW      = 8,
  parameter int DW      = 32,
  parameter int DEPTH   = 8,
  parameter int MAX_LEN = 8,
  parameter int IDW     = 2,
  parameter int MAX_OUT = 4,
  parameter int AXAW    = 8
) (
  input  logic            clk,
  input  logic            rst_n,
  // APB3 配置通道
  input  logic [AW-1:0]   paddr,
  input  logic            psel,
  input  logic            penable,
  input  logic            pwrite,
  input  logic [DW-1:0]   pwdata,
  output logic [DW-1:0]   prdata,
  output logic            pready,
  output logic            pslverr,
  // AXI4 写地址通道
  input  logic [IDW-1:0]  awid,
  input  logic [AXAW-1:0] awaddr,
  input  logic [7:0]      awlen,
  input  logic [2:0]      awsize,
  input  logic [1:0]      awburst,
  input  logic            awvalid,
  output logic            awready,
  // AXI4 写数据通道
  input  logic [DW-1:0]   wdata,
  input  logic [DW/8-1:0] wstrb,
  input  logic            wlast,
  input  logic            wvalid,
  output logic            wready,
  // AXI4 写响应通道
  output logic [IDW-1:0]  bid,
  output logic [1:0]      bresp,
  output logic            bvalid,
  input  logic            bready,
  // AXI4 读地址通道
  input  logic [IDW-1:0]  arid,
  input  logic [AXAW-1:0] araddr,
  input  logic [7:0]      arlen,
  input  logic [2:0]      arsize,
  input  logic [1:0]      arburst,
  input  logic            arvalid,
  output logic            arready,
  // AXI4 读数据通道
  output logic [IDW-1:0]  rid,
  output logic [DW-1:0]   rdata,
  output logic [1:0]      rresp,
  output logic            rlast,
  output logic            rvalid,
  input  logic            rready
);
  logic       flush;
  logic       fifo_empty;
  logic       fifo_full;
  logic [7:0] fifo_count;

  refsub_apb_regs #(
    .AW     (AW),
    .DW     (DW),
    .MAX_LEN(MAX_LEN)
  ) u_regs (
    .clk       (clk),
    .rst_n     (rst_n),
    .paddr     (paddr),
    .psel      (psel),
    .penable   (penable),
    .pwrite    (pwrite),
    .pwdata    (pwdata),
    .prdata    (prdata),
    .pready    (pready),
    .pslverr   (pslverr),
    .fifo_empty(fifo_empty),
    .fifo_full (fifo_full),
    .fifo_count(fifo_count),
    .flush     (flush)
  );

  refsub_axi_fifo #(
    .DW     (DW),
    .DEPTH  (DEPTH),
    .MAX_LEN(MAX_LEN),
    .IDW    (IDW),
    .MAX_OUT(MAX_OUT),
    .AXAW   (AXAW)
  ) u_fifo (
    .clk       (clk),
    .rst_n     (rst_n),
    .awid      (awid),
    .awaddr    (awaddr),
    .awlen     (awlen),
    .awsize    (awsize),
    .awburst   (awburst),
    .awvalid   (awvalid),
    .awready   (awready),
    .wdata     (wdata),
    .wstrb     (wstrb),
    .wlast     (wlast),
    .wvalid    (wvalid),
    .wready    (wready),
    .bid       (bid),
    .bresp     (bresp),
    .bvalid    (bvalid),
    .bready    (bready),
    .arid      (arid),
    .araddr    (araddr),
    .arlen     (arlen),
    .arsize    (arsize),
    .arburst   (arburst),
    .arvalid   (arvalid),
    .arready   (arready),
    .rid       (rid),
    .rdata     (rdata),
    .rresp     (rresp),
    .rlast     (rlast),
    .rvalid    (rvalid),
    .rready    (rready),
    .flush     (flush),
    .fifo_empty(fifo_empty),
    .fifo_full (fifo_full),
    .fifo_count(fifo_count)
  );
endmodule
