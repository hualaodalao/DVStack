# hdl/vip — 可选协议 VIP（随 wheel 安装）

每个协议一个子目录，内含 interface、package 与 filelist `<proto>.f`；在 `components.yaml` 登记为 `kind: vip`，
用户在 `dv.toml [components].load` 中按需加载，未选的不进 filelist。VIP 只依赖 `uvm_pkg`，
接入统一走 tb 侧的 `dvstack_vip_adapter`。

| 组件 | 目录 | 用途 |
|---|---|---|
| `vip.apb` | `apb/` | APB3 master（driver + monitor） |
| `vip.axi` | `axi/` | AXI4 master（发激励）+ AXI4 slave（内存模型） |

AXI4 的 passive monitor、协议检查器与跨 ID 乱序响应未提供。
