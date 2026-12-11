// AXI4 主口 copy engine：一次 AR 突发读满缓冲，再一次 AW + W 突发写出，最后等 B。
// 单 ID、固定 INCR、size=4 字节；n_words 为 0 或超过 MAX_WORDS 时直接置 done。
module vipdemo_axi_copy (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        start,
  input  logic [31:0] src,
  input  logic [31:0] dst,
  input  logic [31:0] n_words,
  output logic        busy,
  output logic        done,
  output logic [3:0]  awid,
  output logic [31:0] awaddr,
  output logic [7:0]  awlen,
  output logic [2:0]  awsize,
  output logic [1:0]  awburst,
  output logic        awvalid,
  input  logic        awready,
  output logic [31:0] wdata,
  output logic [3:0]  wstrb,
  output logic        wlast,
  output logic        wvalid,
  input  logic        wready,
  input  logic [3:0]  bid,
  input  logic [1:0]  bresp,
  input  logic        bvalid,
  output logic        bready,
  output logic [3:0]  arid,
  output logic [31:0] araddr,
  output logic [7:0]  arlen,
  output logic [2:0]  arsize,
  output logic [1:0]  arburst,
  output logic        arvalid,
  input  logic        arready,
  input  logic [3:0]  rid,
  input  logic [31:0] rdata,
  input  logic [1:0]  rresp,
  input  logic        rlast,
  input  logic        rvalid,
  output logic        rready
);
  localparam int unsigned MAX_WORDS  = 256;
  localparam logic [1:0]  BURST_INCR = 2'b01;

  typedef enum logic [2:0] {S_IDLE, S_AR, S_R, S_AW, S_W, S_B} st_t;

  st_t         st;
  logic [31:0] copy_buf [MAX_WORDS];
  logic [31:0] s_src, s_dst;
  logic [8:0]  s_n;
  logic [8:0]  idx;

  always_comb begin
    awvalid = 1'b0;
    awid    = '0;
    awaddr  = '0;
    awlen   = '0;
    awsize  = 3'd2;
    awburst = BURST_INCR;
    wvalid  = 1'b0;
    wdata   = '0;
    wstrb   = 4'hF;
    wlast   = 1'b0;
    bready  = 1'b0;
    arvalid = 1'b0;
    arid    = '0;
    araddr  = '0;
    arlen   = '0;
    arsize  = 3'd2;
    arburst = BURST_INCR;
    rready  = 1'b0;
    case (st)
      S_AR: begin
        arvalid = 1'b1;
        araddr  = s_src;
        arlen   = 8'(s_n - 9'd1);
      end
      S_R:  rready = 1'b1;
      S_AW: begin
        awvalid = 1'b1;
        awaddr  = s_dst;
        awlen   = 8'(s_n - 9'd1);
      end
      S_W: begin
        wvalid = 1'b1;
        wdata  = copy_buf[idx];
        wlast  = (idx == s_n - 9'd1);
      end
      S_B:  bready = 1'b1;
      default: ;
    endcase
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      st    <= S_IDLE;
      busy  <= 1'b0;
      done  <= 1'b0;
      s_src <= '0;
      s_dst <= '0;
      s_n   <= '0;
      idx   <= '0;
    end else begin
      case (st)
        S_IDLE: begin
          if (start) begin
            done <= 1'b0;
            if (n_words == 32'd0 || n_words > 32'(MAX_WORDS)) begin
              done <= 1'b1;
            end else begin
              s_src <= src;
              s_dst <= dst;
              s_n   <= n_words[8:0];
              idx   <= '0;
              busy  <= 1'b1;
              st    <= S_AR;
            end
          end
        end
        S_AR: if (arready) st <= S_R;
        S_R: begin
          if (rvalid) begin
            copy_buf[idx] <= rdata;
            if (rlast) begin
              idx <= '0;
              st  <= S_AW;
            end else begin
              idx <= idx + 9'd1;
            end
          end
        end
        S_AW: if (awready) st <= S_W;
        S_W: begin
          if (wready) begin
            if (wlast) st <= S_B;
            else       idx <= idx + 9'd1;
          end
        end
        S_B: begin
          if (bvalid) begin
            busy <= 1'b0;
            done <= 1'b1;
            st   <= S_IDLE;
          end
        end
        default: st <= S_IDLE;
      endcase
    end
  end
endmodule
