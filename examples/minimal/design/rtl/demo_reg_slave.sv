// 行为级寄存器 slave：写口在 clk 上升沿写 mem[addr]，读口组合读 mem[addr]
module demo_reg_slave #(
  parameter int WIDTH = 8,
  parameter int DEPTH = 8
) (
  input  logic             clk,
  input  logic             rst_n,
  input  logic             wr,
  input  logic [7:0]       addr,
  input  logic [WIDTH-1:0] wdata,
  output logic [WIDTH-1:0] rdata
);
  logic [WIDTH-1:0] mem [0:DEPTH-1];

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (int i = 0; i < DEPTH; i++) mem[i] <= '0;
    end else if (wr) begin
      mem[addr % DEPTH] <= wdata;
    end
  end

  assign rdata = mem[addr % DEPTH];
endmodule
