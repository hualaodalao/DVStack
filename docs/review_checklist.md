# Review Checklist

每类评审逐项打勾才算完成；review 结论写回 testplan 的 `status`（draft → reviewed → passing → covered → signed）。

---

## 1. testplan review（RTL freeze 前）

- [ ] 每个 spec feature 都有对应 `feature` 条目，名称与 spec 可对上
- [ ] 每个 testpoint 有清晰的一句描述，不带歧义
- [ ] priority 已标：P0 签核必需 / P1 重要 / P2 补充；P0 总量可控
- [ ] method 已选且只选一种主方法；formal 只用于可收敛的控制逻辑
- [ ] 每个 testpoint 至少一个 case，或 method=formal 时有 property
- [ ] `dv testplan check` 通过：无孤儿 case、coverage 名对应 testpoint、config 存在
- [ ] 覆盖点已列：covergroup/coverpoint 与要证的性质对应，没有"为覆盖而覆盖"的点
- [ ] 复用核对：哪些 testpoint 可复用其他 DUT 的 case/VIP

---

## 2. env review（env 首版跑通后）

- [ ] test/env/sequence 全部继承 `dvstack_*` 基类；只实现 hook，无 phase 覆盖
- [ ] `dv lint` 通过
- [ ] VIP 以 active/passive 明确配置；SoC 预留的接口已用 passive 模式验证
- [ ] scoreboard 检查项列出：比对什么、何时报 mismatch、mismatch 是否计入 `DV_RESULT`
- [ ] config 对象完整：所有 case 可变项都来自 cfg，代码里无 plusarg/宏字面量
- [ ] clock/reset/timeout 由基类统一管理；每个 case 结束有明确结束条件，不靠 timeout 过
- [ ] wrapper 按模板编写，端口与 design `filelists/<repo>.dv.f` 顶层模块一致
- [ ] wrapper 只做端口映射：无 `always`/`initial`/class/plusarg；`<dut>_top` 不直接例化 DUT
- [ ] 参数链完整：`<dut>_top` parameter → wrapper → DUT，tb config `params:` 能改到 DUT（`build.log` 里核对 `-G`）
- [ ] bind 断言在 `tb/<dut>/top/` 并写进 `<dut>_tb.f`；断言失败不自己结束仿真
- [ ] 至少一个 case 端到端 PASS 并输出 `DV_RESULT`

---

## 3. code review（每个 case 合入前）

- [ ] 文件名 = case 名，符合 `<dut>_tp<nn>_<mm>_<kind>_<idx>`，已登记到 testplan
- [ ] 已加入对应 tier 的 testlist，带 `tp` 字段
- [ ] 有自检路径（scoreboard 或显式检查），不是"跑完不报错就算过"
- [ ] 无 `+plusarg` 字面量、无 `` `宏 ``、无硬编码路径、无硬编码 seed
- [ ] sequence 经 virtual sequencer 启动；随机变量有合理 constraint
- [ ] 新增 coverage 已登记到 testplan `coverage:`
- [ ] `dv run -t <case>` PASS；随机 case 至少 3 个 seed 通过

---

## 4. C case review（每个 c case 合入前）

- [ ] `c_cases/<dut>/selftest/<case>/<case>.c` 存在，入口是 `int <case>_main(void)`；`tests/<dut>/c/<case>.sv` 与之同名
- [ ] 结论用 `dv_status(DV_STATUS_PASS | DV_STATUS_FAIL)` 回报；失败路径每条都回报 FAIL，不是"跑完不报错就算过"
- [ ] C 源码只 include `dvstack_c_plat.h` 与自己的头：没有仿真器头（`verilated*.h` / `svdpi.h` / `vpi.h` / `uvm_dpi.svh`）、没有 `main`、没有硬编码路径
- [ ] DPI 可见符号（`<case>_main` 与被 tb import 的 golden 函数）都带 `DVSTACK_C_API`
- [ ] golden 函数确实被 `tb/<dut>/` 里 `import "DPI-C"` 用到（否则 `dv lint` 会 warn，scoreboard 也没在做数值对照）
- [ ] 桥只实现四个 hook（`wait_ready` / `wait_tick` / `c_write32` / `c_read32`），不做 phase 覆盖；期望事务写进 `sb.exp_imp`，与 driver 同构
- [ ] SV case 把 agent 设 passive（`cfg.is_active = 0`），`run_test_sequence()` 留空，不自己 raise objection
- [ ] `dv lint` 通过（C1–C6 + 反向规则）；`dv run -t <case>` 输出 `DV_RESULT … STATUS=PASS` 且 `result.yaml` 的 `c_status: 1`
- [ ] 负向自检至少做过一次：改错 golden 期望或让 C 回报 FAIL，确认 case FAIL、退出码 1
- [ ] 可复用性：C 测试不含仿真器相关假设（换平台层实现即可上 FPGA/硅后）

---

## 5. formal review（每个 property 合入前）

- [ ] property 模块名 = 文件名，只声明 `input` 端口，端口名等于 DUT 端口或内部信号名，位宽与 DUT 一致
- [ ] 断言带标签并写在 `always @(posedge clk)` 里；需要前一拍的值用显式寄存器（带初值），不用过去采样系统函数
- [ ] 每条 `assume` 都有标签，且逐条确认没有过约束（过约束会让证明变空真）
- [ ] 至少一条 `cover` 覆盖断言前提；`dv formal --mode cover` 确认可达（防空真）
- [ ] `formal/<dut>.yaml` 的 `top:` 与 design filelist 顶层模块一致；负向用例用 `expect:` 声明期望
- [ ] `dv formal` 全部 `verdict=ok`；`bounded_pass` 的 case 在 testplan 里写明 depth 与"不等于证明"
- [ ] `proved` 的 case 在报告里核对归纳引擎确实闭合（日志含 `successful proof by k-induction` 或 pdr PASS）
- [ ] 反例已 triage：真 bug 提 RTL 单，或确认为负向用例并保留 `expect: cex`

---

## 6. coverage review（每次收敛前）

- [ ] `coverage/<dut>.yaml` 的 `scope` 只含签核对象（默认 `design`；UVM 源永远排除），`exclude` 每条都有理由
- [ ] 阈值与 testplan priority 对应：P0/P1 的 coverage 条目不留缺口
- [ ] covergroup 用 `with function sample(...)`，coverpoint 只引用 sample 参数或 module 级信号；`dv build --cov` 没有 `%Warning-COVERIGN`
- [ ] `cover property` 不带 `disable iff`（Verilator 5.050 内部错误）
- [ ] 新增 covergroup / coverpoint 已登记到 testplan `coverage:`；报告"未登记"一节为空
- [ ] `dv coverage` 报告"缺口"一节为空；未命中 bin 已确认是 case 缺失还是覆盖点设计问题
- [ ] code 数字与 `verilator_coverage --report summary scoped.dat`（cwd = repo root）一致
- [ ] 跨 config 合并只在确认点集一致时用 `--all-configs`
- [ ] 结论 PASS 才进入签核；FAIL 项要么补测，要么在 S12 走可追溯的 waiver

---

## 7. signoff review（每次签核前）

- [ ] `dv gate` 的数据来源就是本次要签核的 run：`--list` 里的 run_id 与 regress / coverage / formal 报告一致
- [ ] `signoff/<dut>.yaml` 的 `tier` 与实际跑的回归 tier 一致（拿 smoke 结果签 nightly 会被 `--regress` 直接拒绝）
- [ ] 每条 waiver 都有真实理由、记录人与批准人，且 `expires` 未过期；没有僵尸 waiver（warnings 里无"没有对应的不达标项"）
- [ ] 每条 waiver 的 `item` 能在 `report.md` 的不达标项表里对上，理由说的是"为什么不补"而不是"暂时没做"
- [ ] `bounded_pass` / `unknown` 的 formal case：要么在 `formal/<dut>.yaml` 显式声明 `expect`，要么 waiver 里写明 depth 与"不等于证明"
- [ ] review 门禁通过：所有 testpoint `status` ≥ `reviewed`；`signed` 由人改，门禁不回写
- [ ] `report.md` 的 verdict 为 PASS 且退出码 0；`summary.json` 归档到签核记录
