# signoff/

`dv gate` 是签核门禁：只读已有的 `regress` / `coverage` / `formal` 产物与 testplan，不重跑任何工具。

- `signoff/<dut>.yaml`：`tier:`（smoke / nightly / weekend，缺省 nightly）、`gates:`（缺省四项全开）、
  `waivers:`（带期限的例外）。
- 每条 waiver 必须写全 `id` / `gate` / `item` / `reason` / `owner` / `approved_by` / `expires`
  （`ticket` 可选）；`expires` 过期后对应项重新阻断，未被引用的 waiver 只告警。
- `item` 的写法：regress 写 testpoint id；coverage 写条目名、`code:<type>`、`functional` 或
  `gap:<条目>`；formal 写 case 名；review 写 testpoint id。数据源缺失与 testlist 陈旧不可 waiver。
- `dv gate [--dut D] [--tier T] [--regress ID] [--formal ID] [--coverage ID] [--list]`，
  产物在 `signoff/results/<run_id>/`：`summary.json`、`report.md`，另有 `history.jsonl`。
- 退出码：四项门禁全部 pass / waived / na 为 0，否则 1。判定细则见框架仓库的 `docs/gate_guide.md`。
