from pathlib import Path


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def _table(header: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out


def _repro(r: dict) -> str:
    cmd = f"dv run -t {r['test']} --dut {r['dut']} --config {r['config']} --seed {r['seed']}"
    if r.get("wave"):
        cmd += f" ; dv wave --run-dir {Path(r['wave']).parent.as_posix()}"
    return f"`{cmd}`"


def render_report(summary: dict, show_all: bool = False) -> str:
    tl, c = summary["testlist"], summary["counts"]
    results = summary["results"]
    bad = [r for r in results if r["verdict"] == "bad"]
    expected = [r for r in results if r.get("expect") == "fail" and r["verdict"] == "ok"]

    lines = [f"# 回归报告 — {summary['run_id']}", "",
             f"- testlist：`{tl['path']}`（sha256 {tl['sha256'][:12]}），dut {tl['dut']}，tier {tl['tier']}",
             f"- 时间：{summary['started_at']} → {summary['finished_at']}（{summary['duration_s']}s）",
             f"- 仿真器：{summary['toolchain']['sim']} {summary['toolchain']['version']}",
             f"- 结果：jobs {c['jobs']}，ok {c['ok']}，bad {c['bad']}"
             f"（pass {c['pass']} / fail {c['fail']} / crash {c['crash']} / timeout {c['timeout']}）",
             f"- dvstack {summary['dvstack_version']}，产物目录 `{summary['run_dir']}`", ""]

    lines += ["## 失败聚类", ""]
    if summary["clusters"]:
        rows = [[f"`{g['sig']}`", g["count"], ", ".join(g["tests"]), ", ".join(g["configs"]),
                 ", ".join(str(s) for s in g["seeds"]), ", ".join(g["tps"]),
                 f"`{g['example']['log']}`"] for g in summary["clusters"]]
        lines += _table(["签名", "次数", "tests", "configs", "seeds", "tps", "代表日志"], rows)
        lines += ["", "首个错误行：", ""]
        for g in summary["clusters"]:
            if g["example"]["error_line"]:
                lines.append(f"- `{g['sig']}` → {g['example']['error_line']}")
    else:
        lines += ["无失败。"]
    lines.append("")

    lines += ["## 失败明细", ""]
    if bad:
        rows = [[r["test"], r.get("tp", ""), r["config"], r["seed"], r.get("iteration", 1),
                 r["kind"] + (" (nondeterministic)" if r.get("nondeterministic") else ""),
                 f"{r.get('error_id', '')}: {r.get('error_msg', '')}".strip(": "),
                 f"`{r['log']}`", _repro(r)] for r in bad]
        lines += _table(["test", "tp", "config", "seed", "iter", "kind", "首个错误", "日志", "复现"], rows)
    else:
        lines += ["无失败。"]
    lines.append("")

    lines += ["## 按 testpoint / config 汇总", ""]
    tp_rows, cfg_rows = [], []
    for key, rows in (("tp", tp_rows), ("config", cfg_rows)):
        agg: dict[str, list[int]] = {}
        for r in results:
            k = r.get(key) or "-"
            a = agg.setdefault(k, [0, 0])
            a[1] += 1
            a[0] += 1 if r["verdict"] == "bad" else 0
        rows += [[k, v[0], v[1]] for k, v in sorted(agg.items())]
    lines += _table(["tp", "bad", "jobs"], tp_rows)
    lines += [""]
    lines += _table(["config", "bad", "jobs"], cfg_rows)
    lines.append("")

    if expected:
        lines += ["## expected-fail（符合期望）", ""]
        rows = [[r["test"], r["config"], r["seed"], r["kind"], f"`{r['log']}`"] for r in expected]
        lines += _table(["test", "config", "seed", "kind", "日志"], rows)
        lines.append("")

    if show_all:
        lines += ["## 全部 job", ""]
        rows = [[r["test"], r["config"], r["seed"], r.get("iteration", 1), r["kind"],
                 r["verdict"], r["seconds"], f"`{r['log']}`"] for r in results]
        lines += _table(["test", "config", "seed", "iter", "kind", "verdict", "秒", "日志"], rows)
        lines.append("")

    return "\n".join(lines)
