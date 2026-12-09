# Review Checklist

三类评审，每项打勾才算完成；review 结论写回 testplan 的 `status`（draft → reviewed → passing → covered → signed）。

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
