# vip/apb — 最小 APB3 VIP

只依赖 `uvm_pkg`；在 `dv.toml` 的 `[components].load` 里写 `vip.apb` 加载。

| 文件 | 内容 |
|---|---|
| `dvstack_vip_apb_if.sv` | `dvstack_vip_apb_if`：固定 32 位地址/数据 |
| `dvstack_vip_apb_pkg.sv` | `apb_txn` / `apb_sequencer` / `apb_driver` / `apb_monitor` / `apb_agent` |
| `apb.f` | 上面两个文件（interface 在 package 之前） |

## 用法

```systemverilog
import dvstack_vip_apb_pkg::*;

apb_agent agt;
agt = apb_agent::type_id::create("apb_agt", this);
agt.vif    = apb_vif;          // 显式句柄，不走 config_db
agt.active = cfg.is_active;    // 0 时只有 monitor
```

- driver 在 access 握手后把 `prdata`/`pslverr` 写回 `req`，所以 `apb_txn` 可以直接给 `dvstack_reg_adapter_base #(apb_txn)` 用。
- monitor 在 `psel && penable && pready` 那一拍发一笔完整事务到 `ap`。
- tb 侧用 `dvstack_vip_adapter #(apb_txn, <dv_txn>)` 把 `ap` 转成 dvstack 事务再送 scoreboard。

## 限制

零等待从口之外的时序（多拍 `pready` 拉低）由 driver 的 `pready` 等待循环覆盖；不含 APB4、`PSTRB`、`PPROT`。
