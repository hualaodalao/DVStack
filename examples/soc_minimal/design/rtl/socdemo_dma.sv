// 描述符链 DMA：取 4 字描述符 → 逐字读源写目的 → 按 next 继续；顺序化，不做取指预取。
// 语义真源见 design/README.md。
module socdemo_dma (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        start,
  input  logic [31:0] desc_addr,
  output logic        busy,
  output logic        done,
  output logic        err,
  // SRAM dma 端口
  output logic        dma_valid,
  input  logic        dma_ready,
  output logic        dma_we,
  output logic [9:0]  dma_addr,
  output logic [31:0] dma_wdata,
  input  logic [31:0] dma_rdata
);
  typedef enum logic [1:0] { ST_IDLE, ST_FETCH, ST_RD, ST_WR } state_e;

  state_e      state;
  logic [9:0]  ptr;      // 当前描述符首字索引
  int unsigned idx;      // 描述符内第几个字
  int unsigned cnt;      // 当前描述符已搬运的字数
  logic [31:0] d_src;
  logic [31:0] d_dst;
  logic [31:0] d_len;
  logic [31:0] d_next;
  logic [31:0] hold;

  assign busy      = (state != ST_IDLE);
  assign dma_valid = (state != ST_IDLE);
  assign dma_we    = (state == ST_WR);
  assign dma_wdata = hold;

  always_comb begin
    dma_addr = ptr;
    if (state == ST_FETCH)    dma_addr = 10'(ptr + idx);
    else if (state == ST_RD)  dma_addr = 10'(d_src[11:2] + cnt);
    else if (state == ST_WR)  dma_addr = 10'(d_dst[11:2] + cnt);
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state  <= ST_IDLE;
      ptr    <= '0;
      idx    <= 0;
      cnt    <= 0;
      d_src  <= '0;
      d_dst  <= '0;
      d_len  <= '0;
      d_next <= '0;
      hold   <= '0;
      done   <= 1'b0;
      err    <= 1'b0;
    end else begin
      done <= 1'b0;
      err  <= 1'b0;
      case (state)
        ST_IDLE: begin
          if (start) begin
            ptr   <= desc_addr[11:2];
            idx   <= 0;
            state <= ST_FETCH;
          end
        end
        ST_FETCH: begin
          if (dma_ready) begin
            case (idx)
              0:       d_src  <= dma_rdata;
              1:       d_dst  <= dma_rdata;
              2:       d_len  <= dma_rdata;
              default: d_next <= dma_rdata;
            endcase
            if (idx == 3) begin
              idx <= 0;
              // 描述符取完才决定下一步；len == 0 视为非法描述符，链终止并报 err
              if (d_len == 32'h0) begin
                err   <= 1'b1;
                state <= ST_IDLE;
              end else begin
                cnt   <= 0;
                state <= ST_RD;
              end
            end else begin
              idx <= idx + 1;
            end
          end
        end
        ST_RD: begin
          if (dma_ready) begin
            hold  <= dma_rdata;
            state <= ST_WR;
          end
        end
        ST_WR: begin
          if (dma_ready) begin
            if (cnt + 1 == d_len) begin
              cnt <= 0;
              if (d_next == 32'h0) begin
                done  <= 1'b1;
                state <= ST_IDLE;
              end else begin
                ptr   <= d_next[11:2];
                idx   <= 0;
                state <= ST_FETCH;
              end
            end else begin
              cnt   <= cnt + 1;
              state <= ST_RD;
            end
          end
        end
        default: state <= ST_IDLE;
      endcase
    end
  end
endmodule
