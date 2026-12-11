// AXI4 数据通道接口：clk 由 top 从 clk_rst_if 引入。
interface refsub_axi_if;
  logic        clk;
  // 写地址通道
  logic [1:0]  awid;
  logic [7:0]  awaddr;
  logic [7:0]  awlen;
  logic [2:0]  awsize;
  logic [1:0]  awburst;
  logic        awvalid;
  logic        awready;
  // 写数据通道
  logic [31:0] wdata;
  logic [3:0]  wstrb;
  logic        wlast;
  logic        wvalid;
  logic        wready;
  // 写响应通道
  logic [1:0]  bid;
  logic [1:0]  bresp;
  logic        bvalid;
  logic        bready;
  // 读地址通道
  logic [1:0]  arid;
  logic [7:0]  araddr;
  logic [7:0]  arlen;
  logic [2:0]  arsize;
  logic [1:0]  arburst;
  logic        arvalid;
  logic        arready;
  // 读数据通道
  logic [1:0]  rid;
  logic [31:0] rdata;
  logic [1:0]  rresp;
  logic        rlast;
  logic        rvalid;
  logic        rready;
  // 观测探针：由 wrapper 从 DUT 内部引出，只给 coverage 与调试用，scoreboard 不依赖它们
  logic        fifo_full;
  logic        fifo_empty;
  logic [7:0]  fifo_count;
  logic        flush;
endinterface
