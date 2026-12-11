// APB3 VIP 接口：固定 32 位地址/数据；master 与 slave VIP 共用这一组信号
interface dvstack_vip_apb_if;
  logic        clk;
  logic        rst_n;
  logic        psel;
  logic        penable;
  logic        pwrite;
  logic [31:0] paddr;
  logic [31:0] pwdata;
  logic [31:0] prdata;
  logic        pready;
  logic        pslverr;
endinterface
