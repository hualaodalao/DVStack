// 双端口 SRAM：cpu 端口固定优先，dma 端口只在 cpu 空闲的那一拍获得访问。
// 异步读、同步写；同一拍最多一个端口完成握手，观测侧因此不会看到同拍双写。
module socdemo_sram #(
  parameter int WORDS = 1024
) (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        cpu_valid,
  output logic        cpu_ready,
  input  logic        cpu_we,
  input  logic [9:0]  cpu_addr,
  input  logic [31:0] cpu_wdata,
  output logic [31:0] cpu_rdata,
  input  logic        dma_valid,
  output logic        dma_ready,
  input  logic        dma_we,
  input  logic [9:0]  dma_addr,
  input  logic [31:0] dma_wdata,
  output logic [31:0] dma_rdata
);
  logic [31:0] mem [WORDS];

  assign cpu_ready = 1'b1;
  assign dma_ready = !cpu_valid;

  assign cpu_rdata = mem[cpu_addr];
  assign dma_rdata = mem[dma_addr];

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      for (int i = 0; i < WORDS; i++) mem[i] <= '0;
    end else if (cpu_valid && cpu_we) begin
      mem[cpu_addr] <= cpu_wdata;
    end else if (dma_valid && dma_ready && dma_we) begin
      mem[dma_addr] <= dma_wdata;
    end
  end
endmodule
