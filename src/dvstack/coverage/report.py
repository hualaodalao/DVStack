def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _table(header: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out


def render_report(summary: dict) -> str:
    lines = [f"# 覆盖率报告 — {summary['run_id']}", "",
             f"- dut {summary['dut']}，config {', '.join(summary['configs']) or '-'}，"
             f"scope {', '.join(summary['scope'])}"
             + (f"，exclude {summary['exclude']}" if summary["exclude"] else ""),
             f"- 时间：{summary['started_at']}（dvstack {summary['dvstack_version']}）",
             f"- 阈值来源：{summary['settings'] or '未配置 coverage/<dut>.yaml（只统计，不判定）'}",
             f"- 结论：**{summary['verdict'].upper()}**"
             f"（合并 {summary['merged_points']} 点，签核口径 {summary['scoped_points']} 点）", ""]

    art = summary["artifacts"]
    lines += ["## 产物", "",
              f"- `{art['merged']}`：全量合并，工具原生（可被 verilator_coverage / 后续商业工具直接读与再合并）",
              f"- `{art['scoped']}`：scope/exclude 过滤后的签核子集，dv 的统计与 annotate 以它为准"]
    if art.get("info"):
        lines.append(f"- `{art['info']}`：lcov（verilator_coverage --write-info）")
    else:
        lines.append("- coverage.info：未产出（verilator_coverage 不可用）")
    if art.get("annotate"):
        lines.append(f"- `{art['annotate']}`：源码标注（verilator_coverage --annotate）")
    else:
        lines.append("- annotate/：未产出（需要 --annotate）")
    lines.append("")

    lines += ["## 数据来源", ""]
    lines += _table(["run", "test", "config", "seed", "kind", "dat"],
                    [[s["run_id"], s["test"], s["config"], s["seed"], s["kind"], f"`{s['dat']}`"]
                     for s in summary["sources"]])
    lines.append("")

    lines += ["## code coverage（签核口径）", ""]
    if summary["code"]:
        rows = [[t, v["hit"], v["total"], f"{v['pct']}%",
                 "-" if v["threshold"] is None else f"{v['threshold']}%",
                 "PASS" if v["ok"] else "FAIL"] for t, v in summary["code"].items()]
        lines += _table(["type", "covered", "total", "pct", "threshold", "verdict"], rows)
    else:
        lines += ["scope 内没有 code 覆盖点。"]
    lines.append("")

    lines += ["## functional coverage（testplan 对账）", ""]
    if summary["functional"]:
        rows = [[r["tp"], f"`{r['coverage']}`", f"{r['hit']}/{r['total']}", f"{r['pct']}%",
                 "<br>".join(r["uncovered"]) or "-"] for r in summary["functional"]]
        lines += _table(["testpoint", "coverage", "bins hit/total", "pct", "未命中 bin"], rows)
        lines += ["", f"合计 {summary['functional_hit']}/{summary['functional_total']}"
                      f" = {summary['functional_pct']}%"
                      f"（阈值 {summary['functional_threshold']}%）"]
    else:
        lines += ["testplan 没有登记 coverage 条目。"]
    lines.append("")

    lines += ["## 缺口（阻断）", ""]
    if summary["gaps"]:
        lines += _table(["testpoint", "coverage", "原因"],
                        [[g["tp"], f"`{g['coverage']}`", g["reason"]] for g in summary["gaps"]])
    else:
        lines += ["无缺口。"]
    lines.append("")

    if summary["coverign"]:
        lines += ["## 构建期 COVERIGN（covergroup 被 Verilator 忽略）", ""]
        lines += [f"- {w}" for w in summary["coverign"]]
        lines.append("")

    lines += ["## 未登记（warn）", ""]
    if summary["unregistered"]:
        lines += [f"- {u}" for u in summary["unregistered"]]
    else:
        lines += ["无。"]
    lines.append("")

    lines += ["## 未覆盖 code 点（按文件）", ""]
    if summary["uncovered_files"]:
        rows = [[f["file"], f["count"], ", ".join(f["lines"])] for f in summary["uncovered_files"]]
        lines += _table(["文件", "未覆盖点数", "行号样例"], rows)
        if summary["uncovered_files_total"] > len(summary["uncovered_files"]):
            lines += ["", f"（共 {summary['uncovered_files_total']} 个文件有未覆盖点，"
                          f"只列出前 {len(summary['uncovered_files'])} 个）"]
    else:
        lines += ["无。"]
    lines.append("")

    return "\n".join(lines)
