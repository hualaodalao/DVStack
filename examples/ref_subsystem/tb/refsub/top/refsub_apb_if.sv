// APB3 配置通道接口：clk 由 top 从 clk_rst_if 引入。
interface refsub_apb_if;
  logic        clk;
  logic [7:0]  paddr;
  logic        psel;
  logic        penable;
  logic        pwrite;
  logic [31:0] pwdata;
  logic [31:0] prdata;
  logic        pready;
  logic        pslverr;
endinterface
