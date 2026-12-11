// APB3 从口：配置与状态寄存器。零等待（PREADY 常 1），写数据在 access 相采样，
// prdata / pslverr 只在 access 相有效；只读寄存器被写与未映射地址都回 PSLVERR。
module refsub_apb_regs #(
  parameter int AW      = 8,
  parameter int DW      = 32,
  parameter int MAX_LEN = 8
) (
  input  logic          clk,
  input  logic          rst_n,
  input  logic [AW-1:0] paddr,
  input  logic          psel,
  input  logic          penable,
  input  logic          pwrite,
  input  logic [DW-1:0] pwdata,
  output logic [DW-1:0] prdata,
  output logic          pready,
  output logic          pslverr,
  input  logic          fifo_empty,
  input  logic          fifo_full,
  input  logic [7:0]    fifo_count,
  output logic          flush
);
  localparam logic [DW-1:0] ID_VALUE = 32'h5245_4653;

  localparam logic [AW-1:0] ADDR_ID      = 'h00;
  localparam logic [AW-1:0] ADDR_SCRATCH = 'h04;
  localparam logic [AW-1:0] ADDR_STATUS  = 'h08;
  localparam logic [AW-1:0] ADDR_CTRL    = 'h0C;
  localparam logic [AW-1:0] ADDR_MAXLEN  = 'h10;

  logic [DW-1:0] scratch;
  logic          flush_q;

  wire access = psel && penable;

  assign pready = 1'b1;
  assign flush  = flush_q;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      scratch <= '0;
      flush_q <= 1'b0;
    end else begin
      flush_q <= 1'b0;
      if (access && pwrite) begin
        if (paddr == ADDR_SCRATCH) scratch <= pwdata;
        else if (paddr == ADDR_CTRL) flush_q <= pwdata[0];
      end
    end
  end

  always_comb begin
    prdata  = '0;
    pslverr = 1'b0;
    if (access) begin
      case (paddr)
        ADDR_ID: begin
          prdata  = ID_VALUE;
          pslverr = pwrite;
        end
        ADDR_SCRATCH: prdata = scratch;
        ADDR_STATUS: begin
          prdata  = {16'h0, fifo_count, 6'h0, fifo_full, fifo_empty};
          pslverr = pwrite;
        end
        ADDR_CTRL: prdata = {31'h0, flush_q};
        ADDR_MAXLEN: begin
          prdata  = MAX_LEN;
          pslverr = pwrite;
        end
        default: pslverr = 1'b1;
      endcase
    end
  end
endmodule
