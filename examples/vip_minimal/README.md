# vip_minimal —— 协议 VIP 接入示例

演示 DvStack 的可选组件 `vip.apb` 与 `vip.axi` 怎么进到一个用户仓库：三个 VIP agent 各接 DUT 的一侧，
tb 侧用 `dvstack_vip_adapter` 把 VIP 事务转成自己的事务再进 scoreboard。

```
        ┌──────────── vipdemo_dut ────────────┐
 APB3 ←┤ 寄存器            AXI4 从口 RAM      ├← vip.axi master（发激励）
  vip.apb master           AXI4 主口 copy     ├→ vip.axi slave（当外部内存）
        └─────────────────────────────────────┘
```

## 目录

| 路径 | 内容 |
|---|---|
| `dv.toml` | `[components] load = ["vip.apb", "vip.axi"]` |
| `design/` | DUT：APB3 寄存器 + AXI4 从口 RAM + AXI4 主口 copy engine，见 `design/README.md` |
| `tb/vipdemo/wrappers/` | 平铺端口 ↔ 接口映射 |
| `tb/vipdemo/top/` | 时钟复位、vif 分发、`run_test()` |
| `tb/vipdemo/env/` | adapter / scoreboard / env / 序列，全部继承 dvstack 骨架 |
| `tests/vipdemo/` | 4 个 case：APB、AXI master 读写 RAM、copy engine 定向与随机 |
| `testplan/`、`regress/testlists/` | testplan 唯一真源与 smoke 回归 |

## 跑一遍

```
dv sync            # 写 dv.lock；vip 组件随 wheel 安装，不需要拉取
dv lint            # 结构检查
dv lint filelist   # design 与组件 filelist 契约
dv testplan check
dv run -t vipdemo_tp01_01_dir_01
dv regress         # vipdemo_smoke：6 个 job
```

## VIP 怎么接进来的

1. `dv.toml` 里登记组件名，`dv sync` 把它写进 `dv.lock`（`kind = "vip"`，路径相对 wheel 内的包目录）。
2. `dv build` 生成 `files.f` 时，组件段落在 `uvm_lib` 与 `design` 之间，所以 VIP 的 interface 与 package
   在 tb 之前编译，tb 里可以直接 `import dvstack_vip_apb_pkg::*`。
3. `dv lint` 放行已加载组件提供的 `<x>_pkg`，未登记的包名仍然告警。
4. env 里直接例化 VIP 的 agent，把 vif 赋值过去；VIP 事务经 `dvstack_vip_adapter` 转成 `vipdemo_*_txn`
   再进 `dvstack_scoreboard_base`，期望值由序列写 `exp_imp`。

## VIP 的响应约定

- APB driver 在 access 握手后把 `rdata` / `slverr` 写回 item，所以可以直接配 `dvstack_reg_adapter_base`。
- AXI master driver 请求发出后立即 `item_done()`，响应异步填回 item 并置 `completed`，序列用 `wait_done()` 等；
  `max_outstanding` 限制同时在途的事务数，driver 的 `ap` 在事务完成时发布。
- AXI slave responder 是一个内存模型：`mem_base` / `mem_size` 划定地址范围，`fill` / `read_word`
  供测试 backdoor 预置与校验，越界与 WRAP 回 `SLVERR` 且不改内存。

## 限制

- VIP 只依赖 `uvm_pkg`，固定位宽（AXI4 ID 4 位、地址 32 位、数据 32 位）。
- AXI4 VIP 不做跨 ID 乱序响应，也没有独立的 passive monitor；SoC 级被动监视在 tb 侧用
  `dvstack_monitor_base` 自己写。
