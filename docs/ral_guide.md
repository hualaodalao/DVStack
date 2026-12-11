# 寄存器模型（RAL）接入指南

DvStack **不编译寄存器描述**：`dv` 只读入已经由外部工具生成好的 `uvm_reg` 模型（SystemRDL → peakrdl-uvm、IP-XACT → 任意生成器都行），
框架侧只提供两个基类把模型接到骨架上。寄存器描述文件（`.rdl` 等）留在仓库里只作文档，`dv build` 不看它。

规范条目见 `docs/framework_spec.md` §17；参考实现见 `examples/ref_subsystem/`（`ral/` + `tb/refsub/env/refsub_pkg.sv` + `tests/refsub/directed/refsub_tp05_01_dir_01.sv`）。

---

## 1. 目录与编译顺序

```
<user_repo>/
├── ral/*.sv                        # 外部工具生成的 uvm_reg 包，按文件名排序编译
├── ral/<dut>.rdl                   # 可选：寄存器描述原件，只作文档
├── tb/<dut>/env/<dut>_pkg.sv       # adapter + <dut>_ral 组件，env 里创建
└── tests/<dut>/directed/<case>.sv  # 直接用模型读写寄存器
```

`dv build` 把 `ral/*.sv` 插在 **design 之后、tb 之前**（`files.f` 的 `# ral` 段），所以 tb 包里可以直接 `import <name>_ral_pkg::*;`。
没有 `ral/` 目录就不生成该段，`files.f` 与接入前完全一致。

`dv lint` 对 `import <name>_pkg::*;` 只放行 `dv.toml` 的 duts、框架包（`uvm` / `dvstack`）与 `ral/*.sv` 的包名，其余记 WARN。

---

## 2. 两个基类

### `dvstack_ral_base`（组件，装配流程固化）

| 固化职责 | 说明 |
|---|---|
| `build_phase` | `create_model()` → `create_adapter()` → `lock_model()` → 取 `default_map` → `model.reset()`；任一步为 null 立即 fatal |
| `connect_phase` | `get_sequencer()` → `map.set_sequencer()` → `map.set_auto_predict(1)` → backdoor 分支 → `apply_mapping()` |

| 用户 hook | 返回 |
|---|---|
| `create_model()` | `uvm_reg_block`：实例化生成的 block 并调用它的 `build()` |
| `create_adapter()` | `uvm_reg_adapter` |
| `get_sequencer()` | frontdoor 走的总线 sequencer（一般就是 agent 的 `sqr`） |
| `get_hdl_path_root()` | `backdoor=1` 时的 HDL 路径根 |
| `apply_mapping()` | 装配后的补充（`check_on_read`、额外 map、hdl path 等） |

另有一个非 hook 工具：`set_map_endianness(blk, endian, byte_addressing=1)`——见 §4。

### `dvstack_reg_adapter_base #(BUS_TXN)`

`provides_responses = 0`、`supports_byte_enable = 0`；`reg2bus` / `bus2reg` 固化，只留两个 hook：

| 用户 hook | 职责 |
|---|---|
| `create_txn(rw)` | 按一次总线访问造事务（方向、地址、写数据） |
| `fill_op(txn, rw)` | 把总线响应填回 `rw`（读数据、`rw.status`） |

---

## 3. 最小接入（照抄 refsub）

```systemverilog
// tb/<dut>/env/<dut>_pkg.sv
import refsub_ral_pkg::*;

class refsub_apb_reg_adapter extends dvstack_reg_adapter_base #(refsub_apb_txn);
  `uvm_object_utils(refsub_apb_reg_adapter)

  virtual function refsub_apb_txn create_txn(const ref uvm_reg_bus_op rw);
    refsub_apb_txn t = refsub_apb_txn::type_id::create("ral_txn");
    t.write = (rw.kind == UVM_WRITE);
    t.addr  = rw.addr[7:0];
    t.data  = rw.data[31:0];
    return t;
  endfunction

  virtual function void fill_op(refsub_apb_txn txn, ref uvm_reg_bus_op rw);
    if (rw.kind == UVM_READ) rw.data = {32'h0, txn.rdata};
    rw.status = txn.slverr ? UVM_NOT_OK : UVM_IS_OK;   // 总线错误 → UVM_NOT_OK
  endfunction
endclass

class refsub_ral extends dvstack_ral_base;
  `uvm_component_utils(refsub_ral)
  refsub_apb_agent apb_agt;                 // env 创建后直接赋值

  virtual function uvm_reg_block create_model();
    refsub_regs m = new("refsub_regs");
    m.build();
    set_map_endianness(m, UVM_LITTLE_ENDIAN);
    return m;
  endfunction

  virtual function uvm_reg_adapter create_adapter();
    return refsub_apb_reg_adapter::type_id::create("apb_reg_adapter");
  endfunction

  virtual function uvm_sequencer_base get_sequencer();
    return apb_agt.sqr;
  endfunction
endclass
```

env 里只在 active 时创建（passive 没有 sequencer）：

```systemverilog
    if (cfg.is_active) begin
      ral = refsub_ral::type_id::create("ral", this);
      ral.apb_agt = apb_agt;
    end
```

case 里直接读写，不需要手写序列：

```systemverilog
    if (!$cast(m, denv.ral.model)) `uvm_fatal("REFSUB", "ral model is not refsub_regs")
    m.SCRATCH.write(status, 32'hDEAD_BEEF, UVM_FRONTDOOR);
    m.SCRATCH.read(status, data, UVM_FRONTDOOR);
```

---

## 4. 必须知道的几件事

**driver 要把响应写回 req。** `provides_responses = 0` 时 `uvm_reg_map` 在 `finish_item` 返回后对 **driver 拿到的同一个 item** 调 `bus2reg`，
所以 `drive_item(req)` 必须在总线握手那一拍把读数据与错误写回 `req`（refsub 的 APB driver 在 access 相 posedge 采样 `prdata` / `pslverr`）。
不写回就会拿到全 0 数据。骨架的 `dvstack_driver_base`（`get_next_item → drive_item → item_done`）不需要改。

**不要关 auto item recording。** `uvm_reg_map::perform_accesses` 等的是 item 的 `end` event，而它由 `uvm_transaction::end_tr()` 触发，
`end_tr()` 只在 sequencer 的 auto item recording 打开时才被 `finish_item` 调用。调 `disable_auto_item_recording()` 会让 frontdoor 永远挂住。

**`UVM_NO_ENDIAN` 的 map 必须补字节序。** peakrdl-uvm 生成的 `default_map` 是 `create_map("reg_map", 0, 4, UVM_NO_ENDIAN)`；
UVM 1800.2 下任何物理地址计算都会报 `UVM/REG/MAPNOENDIANESS`，并把全部寄存器塌到同一地址（表现为 `maps to same address` 警告 + 读写全错）。
在 `create_model()` 里 `lock_model()` 之前调 `set_map_endianness(m, UVM_LITTLE_ENDIAN)` 即可——寄存器宽度 = 总线宽度时大小端没有差别；
跨多拍访问的寄存器按总线协议给字节序。

**backdoor 只在支持 DPI 的后端可用。** `uvm_hdl_*` 走 DPI，Verilator 固定 `+define+UVM_NO_DPI`，只剩 fatal stub。
`Backend.hdl_backdoor_supported` 为 false 时 `dv build` 追加 `+define+DVSTACK_NO_HDL_BACKDOOR`，
此时 `backdoor = 1` 的 RAL 组件在 `connect_phase` 直接 `UVM_FATAL`（fail-loud，不静默退化成 frontdoor）。

**预测走 auto-predict，不引入 predictor。** `set_auto_predict(1)` 下读写结束即更新镜像值：
写成功后镜像值 = 写入值；总线回错误（`UVM_NOT_OK`）时 UVM 跳过预测并发一条 `PREDICT_NOK` warning，
所以"写只读寄存器"表现为 `status == UVM_NOT_OK` + 镜像值不变（refsub 的 `TP-refsub-05.01` 就断言这两点）。
`check_on_read` 默认关闭，需要读回自检时在 `apply_mapping()` 里 `map.set_check_on_read(1)`。

**RAL 访问仍然走 scoreboard。** adapter 造出来的事务与手写序列的事务走同一条 driver → `exp_ap` / monitor → scoreboard 通路，
所以模型读写同样被影子模型与 C golden 比对，不需要另写一套检查。

---

## 5. 排查清单

| 现象 | 原因 |
|---|---|
| `UVM/REG/MAPNOENDIANESS` + 所有寄存器同地址 | 生成的 map 是 `UVM_NO_ENDIAN`，`create_model()` 里补 `set_map_endianness()` |
| 读回全 0、status 恒为 OK | driver 没把响应写回 `req` |
| frontdoor 挂住不返回 | sequencer 关了 auto item recording（`end` event 不触发） |
| `DVSTACK_RAL` fatal：当前后端不支持 HDL backdoor | `backdoor=1` 但后端 `hdl_backdoor_supported=false`（Verilator） |
| 写只读寄存器报 warning `PREDICT_NOK` | 预期行为：总线错误导致跳过预测，不是错误 |
