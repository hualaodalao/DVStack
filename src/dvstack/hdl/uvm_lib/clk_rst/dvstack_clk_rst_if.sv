// 时钟/复位接口：周期与复位长度只由 dv 经 +DV_CLK_NS / +DV_RST_NS 传入
interface dvstack_clk_rst_if;
  logic clk = 1'b0;
  logic rst_n = 1'b0;

  real clk_ns = 10.0;
  real rst_ns = 100.0;
  string tmp;

  initial begin
    if ($value$plusargs("DV_CLK_NS=%s", tmp)) clk_ns = tmp.atoreal();
    if ($value$plusargs("DV_RST_NS=%s", tmp)) rst_ns = tmp.atoreal();
    forever #(clk_ns / 2.0) clk <= ~clk;
  end

  initial begin
    rst_n = 1'b0;
    #(rst_ns);
    rst_n = 1'b1;
  end
endinterface
