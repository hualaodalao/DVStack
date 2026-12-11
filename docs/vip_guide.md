# 协议 VIP 接入指南

DvStack 随 wheel 提供两个最小协议 VIP：`vip.apb`（APB3 master）与 `vip.axi`（AXI4 master 发激励 + AXI4 slave 当内存）。
用户只在 `dv.toml` 的 `[components].load` 里写组件名，`dv sync` 登记、`dv build` 挂进 `files.f`；
tb 侧例化 VIP 的 agent，事务经 `dvstack_vip_adapter` 转成自己的事务再进 scoreboard。

规范条目见 `docs/framework_spec.md` §18；参考实现见 `examples/vip_minimal/`（dut `vipdemo`，一个 DUT 同时带 APB3 从口、AXI4 从口、AXI4 主口）。

---

## 1. 加载与编译顺序

```toml
# dv.toml
[components]
load = ["vip.apb", "vip.axi"]     # 未写的组件不登记、不进 filelist
```

```
dv sync     # 写 dv.lock 的 [[component]]：kind = "vip"、version、path（相对 wheel 内包目录）、filelist；不拉取、不记 sha256
dv lint     # 结构检查；已加载组件提供的 <x>_pkg 放行，未加载的仍 WARN
dv lint filelist   # design filelist 与组件 filelist 一起检查
dv build    # files.f 里生成 # component <filelist 名> 段
```

`files.f` 顺序：uvm → uvm_lib → **component** → design → ral → tb → tests → tb config defines。
组件段在 uvm_lib 之后、design 之前，所以 VIP 的 interface 与 package 在 tb 之前编译，`tb/<dut>/env/<dut>_pkg.sv` 里可以直接
`import dvstack_vip_apb_pkg::*;`。组件 filelist 里的相对路径按 **filelist 所在目录** 解析并改写成绝对路径。

组件 filelist 与 design filelist 同一套契约（`dv lint filelist` 违反即报错）：不许绝对路径、不许 `..`、路径必须存在、
只允许 `+define+`/`-define`/`+incdir+`/`-v`/`-y`。

---

## 2. `vip.apb` —— APB3 master

| 文件 | 内容 |
|---|---|
| `dvstack_vip_apb_if.sv` | `dvstack_vip_apb_if`：固定 32 位地址/数据（`psel`/`penable`/`pwrite`/`paddr`/`pwdata`/`prdata`/`pready`/`pslverr`） |
| `dvstack_vip_apb_pkg.sv` | `apb_txn` / `apb_sequencer` / `apb_driver` / `apb_monitor` / `apb_agent` |
| `apb.f` | 上面两个文件（interface 在 package 之前） |

`apb_txn`：`write`、`addr`、`wdata` 是激励；`rdata`、`slverr` 在 access 握手那一拍由 driver 写回同一个 item
（所以可以直接配 `dvstack_reg_adapter_base #(apb_txn)`，见 `docs/ral_guide.md`）。

```systemverilog
apb_agent agt;
agt = apb_agent::type_id::create("apb_agt", this);
agt.vif    = apb_vif;            // 显式句柄，不走 config_db
agt.active = cfg.is_active;      // 0 时只建 monitor，没有 sqr/drv
```

- driver：`negedge` 置 setup 相 → 下一个 `negedge` 拉 `penable` → 等 `pready` 的 `posedge` 采样 `prdata`/`pslverr` → `negedge` 撤回。
- monitor：`psel && penable && pready` 那一拍发一笔完整事务到 `ap`。
- 不含 APB4 的 `PSTRB`/`PPROT`。

---

## 3. `vip.axi` —— AXI4 master（发激励）+ slave（内存模型）

| 文件 | 内容 |
|---|---|
| `dvstack_vip_axi_if.sv` | `dvstack_vip_axi_if`：AW/W/B/AR/R，固定 ID 4 位、地址 32 位、数据 32 位 |
| `dvstack_vip_axi_pkg.sv` | `axi_txn` / `axi_sequencer` / `axi_master_driver` / `axi_slave_responder` / `axi_master_agent` / `axi_slave_agent` / `axi_single_seq` |
| `axi.f` | 上面两个文件（interface 在 package 之前） |

信号面只有 id/addr/len/size/burst/valid/ready、wdata/wstrb/wlast、rdata/rresp/rlast、bresp；不含 prot/cache/qos/region/lock/user。

### 3.1 master：发激励

```systemverilog
axi_txn t = axi_txn::type_id::create("t");
t.is_write = 1'b1; t.id = 4'd1; t.addr = 32'h100; t.len = 8'd3; t.size = 3'd2; t.burst = BURST_INCR;
t.alloc_beats();                        // 按 len 分配 data / strb / rresp
t.data[0] = 32'hDEAD_BEEF;              // 写数据逐拍填
axi_single_seq seq = axi_single_seq::type_id::create("seq");
seq.t = t;
seq.start(agt.sqr);                     // 内部 finish_item 后 wait_done()
```

**item 生命周期**：driver 在请求发出后**立即 `item_done()`**，响应异步填回同一个 item（读回 `data[]`/`rresp[]`、`resp`）并置 `completed`。
序列用 `t.wait_done()` 取结果，`max_outstanding`（默认 4）控制同时在途的事务数；`driver.wait_idle()` 等全部收齐。

- `AW` / `W` / `AR` 各一个发送线程，W 拍顺序 = AW 接受顺序；`B` / `R` 由一个采样线程**按 ID 配对**（每 ID 保序）。
- 事务完成时 driver 的 `ap` 发布该 item——master 接 DUT 从口时，这就是 scoreboard 的**实际侧**。
- 一次要发多笔（多笔在途）时用一个批量 item 序列：`start_item`/`finish_item` 逐个发出，最后统一 `wait_done()`。

### 3.2 slave：当外部内存

```systemverilog
axi_slave_agent s_agt;
s_agt = axi_slave_agent::type_id::create("axi_mem", this);
s_agt.vif = axi_vif;
s_agt.rsp.mem_base = 32'h0000_0000;     // 越界地址回 SLVERR 且不改内存
s_agt.rsp.mem_size = 32'h0001_0000;
s_agt.rsp.fill(32'h0, 16, 32'hA5A5_0000);   // backdoor 预置图样
s_agt.rsp.read_word(32'h10);                // backdoor 校验
```

- 内存按字（4 字节）小端，`wstrb` 逐字节掩码写；`write_word(addr, data, strb)` / `read_word(addr)` / `fill(base, n, first)` 是 backdoor API。
- 支持 `INCR` 与 `FIXED`；`WRAP` 与越界地址回 `SLVERR` 且不改内存。
- 响应按接受顺序发出（每 ID 天然保序），`resp_latency` 控制请求到 `valid` 的拍数。
- 事务完成时 responder 的 `ap` 发布该 item——slave 接 DUT 主口时，这就是 scoreboard 的**实际侧**。

---

## 4. adapter 与期望通路

VIP 事务与 scoreboard 的 `T` 不是同一个类型时，用 `dvstack_vip_adapter #(VIP_TXN, DV_TXN)`（`extends uvm_subscriber #(VIP_TXN)`）：

```systemverilog
class vipdemo_axi_adapter extends dvstack_vip_adapter #(axi_txn, vipdemo_axi_txn);
  `uvm_component_utils(vipdemo_axi_adapter)

  virtual function vipdemo_axi_txn convert(axi_txn v);
    vipdemo_axi_txn d = vipdemo_axi_txn::type_id::create("d");
    d.write = v.is_write;
    d.id    = v.id;
    d.addr  = v.addr;
    d.len   = v.len;
    d.resp  = v.resp;
    foreach (v.data[i]) d.data.push_back(v.data[i]);
    foreach (v.strb[i]) d.strb.push_back(v.strb[i]);
    return d;                      // 返回 null 表示丢弃这一笔
  endfunction
endclass
```

连接（`vipdemo_env.connect_extra()`）：

```systemverilog
axi_master_driver d;
if (!$cast(d, axi_m_agt.drv)) `uvm_fatal("VIPDEMO", "axi_m_agt.drv is not axi_master_driver")
d.max_outstanding = max_out;
d.ap.connect(axi_adp.analysis_export);        // VIP → adapter
axi_adp.ap.connect(axi_sb.act_imp);           // adapter → scoreboard 实际侧
```

**连接必须放 `connect_extra()`**：`drv` / `rsp` 是 agent 在自己的 `build_phase` 里创建的，`create_components()` 早于子组件的 build phase，那时句柄还是 null。

期望侧由序列写 `sb.exp_imp`，再起 item 序列：

```systemverilog
denv.axi_sb.exp_imp.write(e);      // 先写期望
bseq.start(denv.axi_m_agt.sqr);    // 再发激励
```

`dvstack_scoreboard_base` 是 **in-order FIFO** 比对（期望入队、实际出队），所以期望顺序必须等于完成顺序。
多笔在途时读可能先于前面的写完成，示例的做法是**只把同方向的相邻事务合成一批**：

```systemverilog
j = i;
while (j < steps.size() && steps[j].is_axi && !steps[j].is_copy &&
       (steps[j].write == steps[i].write)) j++;
run_axi_batch(denv, i, j);
i = j;
```

---

## 5. 限制

- VIP **只依赖 `uvm_pkg`**，不 import `dvstack_pkg`；接入一律靠 tb 侧的 `dvstack_vip_adapter`。
- 位宽固定（APB 32/32；AXI4 ID 4 位、地址 32 位、数据 32 位）。改位宽要改 VIP 源码。
- AXI4 没有独立 passive monitor：`active = 0` 时 agent 不建任何子组件。SoC 级被动监视在 tb 侧用 `dvstack_monitor_base` 自己写。
- 不做跨 ID 乱序响应（响应按接受顺序发出），不做协议检查器，不含 sequence 库。
- `WRAP` 与越界地址回 `SLVERR` 且不改内存。

---

## 6. 排查清单

| 现象 | 原因 |
|---|---|
| `import dvstack_vip_axi_pkg::*` 报 WARN | 组件没写进 `dv.toml [components].load` 或没跑 `dv sync`，`dv.lock` 里没有该 `[[component]]` |
| `dv build` 报 `component filelist not found` | `dv.lock` 里的 path/filelist 与 wheel 内实际文件不符；重跑 `dv sync` |
| `dv lint filelist` 报 `component <name>: ...` | 组件 filelist 违反契约（绝对路径、`..`、未知选项、路径不存在） |
| `connect_extra()` 里 `agt.drv` / `agt.rsp` 为 null | 连接写在了 `create_components()`；子组件的 build phase 还没跑 |
| `axi_m_agt.sqr` 为 null | agent 的 `active = 0`，没有 sequencer；激励只能在 active 下发 |
| scoreboard 报期望与实际方向/ID 不匹配 | 完成顺序与期望顺序不一致（多笔在途时读写混在一批）；按方向分批或改成按 ID 配对 |
| 序列卡在 `wait_done()` | 事务没等到响应；先看 DUT 是否回了 B/R，以及 `max_outstanding` 是否被在途事务占满 |
| 仿真在 time 0 之后无输出地挂住 | 自写 VIP 扩展里用了 `wait(<带函数调用的表达式>)`——Verilator 会一直卡在当前时刻；改成 `@(posedge clk)` 轮询 |
