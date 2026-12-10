"""dv coverage：合并 run 的 dat → scope 过滤 → 统计 → testplan 对账 → 阈值判定 → 报告。"""
import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..flow import FlowError
from ..flow.backends import get_backend
from ..flow.build import build_dir, coverign_warnings
from ..flow.config import resolve_dut
from ..flow.toolchain import load_toolchain, tool_output
from ..regress import result as regress_result
from . import dat, plan as plan_mod, report as report_mod, result as result_mod
from . import scope as scope_mod

MAX_UNCOVERED_FILES = 30
MAX_LINE_SAMPLES = 5


def _rel(root: Path, p) -> str | None:
    if p is None:
        return None
    try:
        return Path(p).relative_to(root).as_posix()
    except ValueError:
        return Path(p).as_posix()


def _latest_run_with_coverage(root: Path) -> str | None:
    best = None
    for path in sorted(regress_result.results_root(root).glob("*/summary.json")):
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if not any(r.get("coverage") for r in data.get("results", [])):
            continue
        key = (data.get("started_at", ""), data.get("run_id", ""))
        if best is None or key > best[0]:
            best = (key, data["run_id"])
    return best[1] if best else None


def _sources_from_run(root: Path, run_id: str) -> list[dict]:
    summary = regress_result.load_summary(root, run_id)
    return [{"run_id": summary["run_id"], "test": r["test"], "config": r["config"],
             "seed": r["seed"], "kind": r["kind"], "dat": r["coverage"]}
            for r in summary.get("results", []) if r.get("coverage")]


def _sources_from_dats(dats: tuple[str, ...]) -> list[dict]:
    return [{"run_id": "external", "test": Path(d).parent.name, "config": "", "seed": "",
             "kind": "", "dat": str(d)} for d in dats]


def _code_stats(points: list, thresholds: dict) -> dict:
    out = {}
    for t in dat.CODE_TYPES:
        pts = [p for p in points if p.get("t") == t]
        if not pts:
            continue
        hit = sum(1 for p in pts if p.count > 0)
        pct = round(100.0 * hit / len(pts), 2)
        th = thresholds.get(t)
        out[t] = {"hit": hit, "total": len(pts), "pct": pct, "threshold": th,
                  "ok": th is None or pct >= th}
    return out


def _uncovered_files(points: list) -> tuple[list[dict], int]:
    agg: dict[str, dict] = {}
    for p in points:
        if p.get("t") not in dat.CODE_TYPES or p.count > 0:
            continue
        a = agg.setdefault(p.get("f"), {"count": 0, "lines": []})
        a["count"] += 1
        line = p.get("l")
        if line and line not in a["lines"] and len(a["lines"]) < MAX_LINE_SAMPLES:
            a["lines"].append(line)
    rows = [{"file": f, "count": v["count"], "lines": v["lines"]}
            for f, v in sorted(agg.items(), key=lambda kv: (-kv[1]["count"], kv[0]))]
    return rows[:MAX_UNCOVERED_FILES], len(rows)


def _coverage_tool(toolchain: dict) -> str | None:
    entry = (toolchain.get("coverage") or {}).get("verilator_coverage") or {}
    check = entry.get("check")
    if not check or tool_output(check) is None:
        return None
    return "verilator_coverage"


def _run_tool(argv: list[str], root: Path) -> int:
    # dat 里的 f 已归一化为 repo 相对路径，工具按 cwd 解析源文件。
    return subprocess.run(argv, cwd=root, capture_output=True, text=True).returncode


def run_coverage(root: Path, project: dict, *, dut: str | None = None, config: str | None = None,
                 run_id: str | None = None, dats: tuple[str, ...] = (),
                 all_configs: bool = False, annotate: bool = False, list_only: bool = False,
                 out=print) -> dict:
    toolchain = load_toolchain()
    backend = get_backend(project["project"]["sim"], toolchain)
    backend.require_coverage()
    dut = resolve_dut(project, dut)

    if dats:
        sources = _sources_from_dats(dats)
    else:
        rid = run_id or _latest_run_with_coverage(root)
        if rid is None:
            raise FlowError("没有带 coverage 的 regress run；先跑 `dv regress --cov`，"
                            "或用 --dat 指定 dat 文件")
        sources = _sources_from_run(root, rid)
    if not sources:
        raise FlowError("数据源里没有 coverage dat")

    configs = sorted({s["config"] for s in sources if s["config"]})
    if config:
        sources = [s for s in sources if s["config"] == config]
        if not sources:
            raise FlowError(f"--config {config} 在数据源里没有 job；可选 {configs}")
        configs = [config]
    elif len(configs) > 1 and not all_configs:
        raise FlowError(f"数据源含多个 config {configs}；用 --config 选一个，"
                        f"或 --all-configs 跨 config 合并（不同 params 的点集不同，求和会失真）")
    elif len(configs) > 1:
        out(f"warn: 跨 config 合并 {configs}；不同 params 编译出的点集不同，分母不可比")

    if list_only:
        for s in sources:
            out(f"{s['run_id']}: {s['test']}@{s['config'] or '-'}#{s['seed']} "
                f"{s['kind'] or '-'} {s['dat']}")
        out(f"coverage: {len(sources)} dat(s) to merge")
        return {"list_only": True, "sources": sources}

    db_paths = []
    for s in sources:
        p = Path(s["dat"])
        p = p if p.is_absolute() else root / p
        if not p.is_file():
            raise FlowError(f"coverage dat 不存在: {p}")
        db_paths.append(p)

    started = datetime.now()
    settings = scope_mod.load_settings(root, dut)
    cats = scope_mod.categories(root, project)
    merged = dat.merge([backend.coverage_points(db_paths, root)])

    h = hashlib.sha256()
    for p in db_paths:
        st = p.stat()
        h.update(f"{p}:{st.st_mtime_ns}:{st.st_size}".encode())
    h.update(json.dumps({"scope": settings["scope"], "exclude": settings["exclude"]},
                        sort_keys=True).encode())
    h.update(__version__.encode())
    rid, rd = result_mod.alloc_run_dir(
        root, f"{dut}_cov_{started.strftime('%Y%m%d')}_{h.hexdigest()[:6]}")

    merged_path = backend.coverage_merge(merged, rd / "merged.dat")
    scoped = [p for p in merged
              if scope_mod.in_scope(scope_mod.classify(p.get("f"), root, cats), settings)
              and not scope_mod.excluded(p.get("f"), settings)]
    scoped_path = backend.coverage_merge(scoped, rd / "scoped.dat")

    code = _code_stats(scoped, settings["thresholds"])
    # functional 点在 tb/UVM class 里，不能按 design scope 过滤，否则会误报缺口。
    func_points = [p for p in merged
                   if scope_mod.classify(p.get("f"), root, cats) not in scope_mod.NEVER_IN_SCOPE]
    assoc = plan_mod.associate(plan_mod.collect(func_points), plan_mod.declared(root, dut))
    f_hit, f_total = plan_mod.functional_pct(assoc["functional"])
    f_pct = round(100.0 * f_hit / f_total, 2) if f_total else 0.0
    f_th = settings["thresholds"]["functional"]
    f_ok = not assoc["functional"] or f_pct >= f_th

    coverign = []
    for cfg in configs:
        coverign += [f"{cfg}: {w}" for w in coverign_warnings(build_dir(root, dut, cfg, True)
                                                               / "build.log")]
    uncovered, uncovered_total = _uncovered_files(scoped)

    info_path = annotate_dir = None
    tool = _coverage_tool(toolchain)
    if tool is None:
        out("warn: verilator_coverage 不可用；跳过 coverage.info 与 annotate（不影响阈值判定）")
    else:
        info_path = rd / "coverage.info"
        if _run_tool([tool, "--write-info", str(info_path), str(scoped_path)], root) != 0:
            out(f"warn: {tool} --write-info 失败；跳过 coverage.info")
            info_path = None
        if annotate:
            annotate_dir = rd / "annotate"
            if _run_tool([tool, "--annotate", str(annotate_dir), str(scoped_path)], root) != 0:
                out(f"warn: {tool} --annotate 失败；跳过 annotate/")
                annotate_dir = None

    ok = all(v["ok"] for v in code.values()) and f_ok and not assoc["gaps"]
    summary = {
        "run_id": rid, "dvstack_version": __version__,
        "started_at": started.isoformat(timespec="seconds"),
        "dut": dut, "configs": configs, "scope": settings["scope"],
        "exclude": settings["exclude"],
        "settings": _rel(root, settings["path"]),
        "sources": sources,
        "merged_points": len(merged), "scoped_points": len(scoped),
        "artifacts": {"merged": _rel(root, merged_path), "scoped": _rel(root, scoped_path),
                      "info": _rel(root, info_path), "annotate": _rel(root, annotate_dir)},
        "code": code, "functional": assoc["functional"],
        "functional_hit": f_hit, "functional_total": f_total, "functional_pct": f_pct,
        "functional_threshold": f_th, "functional_ok": f_ok,
        "gaps": assoc["gaps"], "unregistered": assoc["unregistered"], "coverign": coverign,
        "uncovered_files": uncovered, "uncovered_files_total": uncovered_total,
        "verdict": "pass" if ok else "fail",
        "run_dir": _rel(root, rd),
    }
    summary_path = result_mod.write_summary(rd, summary)
    result_mod.append_history(root, summary)
    report_path = rd / "report.md"
    report_path.write_text(report_mod.render_report(summary))

    out(f"coverage: {rid}: {summary['verdict'].upper()} — "
        + ", ".join(f"{t} {v['pct']}%" for t, v in code.items()))
    out(f"  gaps {len(assoc['gaps'])}, unregistered {len(assoc['unregistered'])}")
    out(f"  merged: {merged_path}")
    out(f"  scoped: {scoped_path}")
    if info_path:
        out(f"  lcov:   {info_path}")
    if annotate_dir:
        out(f"  annotate: {annotate_dir}")
    out(f"  summary: {summary_path}")
    out(f"  report:  {report_path}")
    return summary
