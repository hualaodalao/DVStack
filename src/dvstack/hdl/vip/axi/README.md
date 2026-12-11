# vip/axi — 最小 AXI4 VIP（master 发激励 / slave 当内存）

只依赖 `uvm_pkg`；在 `dv.toml` 的 `[components].load` 里写 `vip.axi` 加载。

| 文件 | 内容 |
|---|---|
| `dvstack_vip_axi_if.sv` | `dvstack_vip_axi_if`：AW/W/B/AR/R，固定 ID 4 位、地址 32 位、数据 32 位 |
| `dvstack_vip_axi_pkg.sv` | `axi_txn` / `axi_sequencer` / `axi_master_driver` / `axi_slave_responder` / `axi_master_agent` / `axi_slave_agent` / `axi_single_seq` |
| `axi.f` | 上面两个文件（interface 在 package 之前） |

## master（发激励）

```systemverilog
axi_txn t = axi_txn::type_id::create("t");
t.is_write = 1'b1; t.id = 4'd1; t.addr = 32'h100; t.len = 8'd3; t.size = 3'd2; t.burst = BURST_INCR;
t.alloc_beats();                       // 按 len 分配 data/strb/rresp
t.data[0] = 32'hDEAD_BEEF;             // 写数据逐拍填
axi_single_seq seq = axi_single_seq::type_id::create("seq");
seq.t = t;
seq.start(agt.sqr);                    // 内部 finish_item 后 wait_done()
```

- driver 在请求发出后立即 `item_done()`，响应异步填回 item（`data`/`rresp`/`resp`）并置 `completed`；
  序列用 `t.wait_done()` 取结果，`max_outstanding` 控制同时在途的事务数（默认 4）。
- 事务完成时 driver 的 `ap` 发布该 item（master 接 DUT 从口时，这就是 scoreboard 的实际侧）。
- `AW` / `W` / `AR` 各一个发送线程，W 顺序 = AW 接受顺序；`B` / `R` 按 ID 配对（每 ID 保序）。

## slave（内存模型）

```systemverilog
axi_slave_agent s_agt;
s_agt = axi_slave_agent::type_id::create("axi_mem", this);
s_agt.vif = axi_vif;
s_agt.rsp.mem_base = 32'h0000_0000;    // 越界地址回 SLVERR
s_agt.rsp.mem_size = 32'h0001_0000;
s_agt.rsp.fill(32'h0, 16, 32'hA5A5_0000);   // backdoor 预置
s_agt.rsp.read_word(32'h10);                // backdoor 校验
```

- 响应按接受顺序发出，`resp_latency` 控制请求到 `valid` 的拍数。
- 支持 `INCR` 与 `FIXED`；`WRAP` 与越界地址回 `SLVERR` 且不改内存。
- 事务完成时 responder 的 `ap` 发布该 item（slave 接 DUT 主口时，这就是 scoreboard 的实际侧）。

## 限制

位宽固定；信号面只有 id/addr/len/size/burst/valid/ready、wdata/wstrb/wlast、rdata/rresp/rlast、bresp
（无 prot/cache/qos/region/lock/user）；不做跨 ID 乱序响应；**没有独立 passive monitor**
（`active = 0` 时 agent 不建任何子组件），SoC 级被动监视另行走 tb 侧的 `dvstack_monitor_base`。
