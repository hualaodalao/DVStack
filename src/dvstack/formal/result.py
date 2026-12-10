import json
from pathlib import Path


def results_root(root: Path) -> Path:
    return root / "formal" / "results"


def case_dir(run_dir: Path, dut: str, config: str, case: str) -> Path:
    return run_dir / dut / config / case


def write_summary(run_dir: Path, summary: dict) -> Path:
    path = run_dir / "summary.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return path


def append_history(root: Path, summary: dict) -> Path:
    path = results_root(root) / "history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    c = summary["counts"]
    rec = {
        "run_id": summary["run_id"], "started_at": summary["started_at"],
        "dut": summary["dut"], "config": summary["config"],
        "cases": c["cases"], "ok": c["ok"], "bad": c["bad"],
        "bad_cases": sorted(r["case"] for r in summary["results"] if r["verdict"] == "bad"),
    }
    with path.open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _table(header: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out


def _labels(items: list[dict]) -> str:
    return ", ".join(f"`{i['label']}`" for i in items) or "-"


def render_report(summary: dict) -> str:
    c, results = summary["counts"], summary["results"]
    status_counts = " / ".join(f"{k} {v}" for k, v in sorted(c.items())
                               if k not in ("cases", "ok", "bad"))
    lines = [f"# formal 报告 — {summary['run_id']}", "",
             f"- 设置：`{summary['settings']}`（top `{summary['top']}`），dut {summary['dut']}，"
             f"config {summary['config']}",
             f"- 时间：{summary['started_at']} → {summary['finished_at']}（{summary['duration_s']}s）",
             f"- 工具：sby {summary['toolchain'].get('sby', '')}｜yosys {summary['toolchain'].get('yosys', '')}"
             f"｜z3 {summary['toolchain'].get('z3', '')}",
             f"- 结果：cases {c['cases']}，ok {c['ok']}，bad {c['bad']}（{status_counts}）",
             f"- dvstack {summary['dvstack_version']}，产物目录 `{summary['run_dir']}`", "",
             "判定语义：`proved` 是无界证明；`bounded_pass` 只是有界通过（depth 内无反例），**不等于证明**；"
             "`cex` 是找到反例；`unknown` 是引擎未给结论；`error` 含零断言守卫与端口/脚本错误。", ""]

    lines += ["## 明细", ""]
    rows = []
    for r in results:
        rows.append([r["case"], r.get("tp", ""), r["mode"], r["depth"], r["engine"],
                     r["status"], r["expect"], r["verdict"], r["seconds"],
                     len(r["asserts"]), len(r["assumes"]), len(r["covers"]),
                     f"`{r['log']}`"])
    lines += _table(["case", "tp", "mode", "depth", "engine", "status", "expect", "verdict",
                     "秒", "assert", "assume", "cover", "日志"], rows)
    lines.append("")

    lines += ["## 断言与假设（assume 需人工确认没有过约束）", ""]
    for r in results:
        lines.append(f"- `{r['case']}`：assert {_labels(r['asserts'])}；"
                     f"assume {_labels(r['assumes'])}；cover {_labels(r['covers'])}")
    lines.append("")

    bad = [r for r in results if r["verdict"] == "bad"]
    lines += ["## 未达期望", ""]
    if bad:
        for r in bad:
            lines.append(f"### {r['case']} — status {r['status']}，expect {r['expect']}")
            lines.append("")
            if r.get("reason"):
                lines.append(f"- 原因：{r['reason']}")
            for f in r.get("failed", []):
                lines.append(f"- 失败断言 `{f['label']}` @ {f['src']} step {f['step']}")
            for u in r.get("unreached", []):
                lines.append(f"- 未到达 cover `{u['label']}` @ {u['src']}")
            for t in r.get("traces", []):
                lines.append(f"- trace：`{t}`（`dv wave --file {t}`）")
            lines.append(f"- 复现：`dv formal -t {r['case']} --dut {r['dut']} --config {r['config']}"
                         f" --mode {r['mode']} --depth {r['depth']}`")
            lines.append("")
    else:
        lines += ["无。", ""]

    cex = [r for r in results if r.get("traces")]
    if cex:
        lines += ["## 反例 / cover 波形", ""]
        for r in cex:
            for t in r["traces"]:
                lines.append(f"- `{r['case']}` → `{t}`")
        lines.append("")

    return "\n".join(lines)
