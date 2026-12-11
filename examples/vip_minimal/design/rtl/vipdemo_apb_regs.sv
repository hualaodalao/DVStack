// APB3 配置/状态寄存器：零等待从口；只读寄存器写、未映射与未对齐地址回 PSLVERR
module vipdemo_apb_regs (
  input  logic        pclk,
  input  logic        preset_n,
  input  logic        psel,
  input  logic        penable,
  input  logic        pwrite,
  input  logic [7:0]  paddr,
  input  logic [31:0] pwdata,
  output logic [31:0] prdata,
  output logic        pready,
  output logic        pslverr,
  output logic [31:0] o_src,
  output logic [31:0] o_dst,
  output logic [31:0] o_len,
  output logic        o_start,
  input  logic        i_busy,
  input  logic        i_done
);
  localparam logic [31:0] ID_VALUE = 32'h5649_5044;

  logic [31:0] scratch;
  logic        aligned;
  logic        mapped;
  logic        ro;

  assign pready  = 1'b1;
  assign aligned = (paddr[1:0] == 2'b00);
  assign mapped  = aligned && (paddr <= 8'h18);
  assign ro      = (paddr == 8'h00) || (paddr == 8'h18);
  assign pslverr = psel && penable && (!mapped || (pwrite && ro));

  always_comb begin
    case (paddr)
      8'h00:   prdata = ID_VALUE;
      8'h04:   prdata = scratch;
      8'h08:   prdata = o_src;
      8'h0C:   prdata = o_dst;
      8'h10:   prdata = o_len;
      8'h14:   prdata = 32'h0;   // start 自清，读回 0
      8'h18:   prdata = {30'h0, i_done, i_busy};
      default: prdata = 32'h0;
    endcase
  end

  always_ff @(posedge pclk or negedge preset_n) begin
    if (!preset_n) begin
      scratch <= '0;
      o_src   <= '0;
      o_dst   <= '0;
      o_len   <= '0;
      o_start <= 1'b0;
    end else begin
      o_start <= 1'b0;
      if (psel && penable && pwrite && !pslverr) begin
        case (paddr)
          8'h04:   scratch <= pwdata;
          8'h08:   o_src   <= pwdata;
          8'h0C:   o_dst   <= pwdata;
          8'h10:   o_len   <= pwdata;
          8'h14:   o_start <= pwdata[0];
          default: ;
        endcase
      end
    end
  end
endmodule
