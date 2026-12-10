import hashlib
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..flow import FlowError
from ..flow.config import load_tb_config, resolve_designs
from ..flow.filelist import define_conflicts
from ..flow.toolchain import verify
from . import elab, plan, result as result_mod, sby

TOOLS = ("sby", "yosys", "z3")


def _rel(root: Path, p: Path | None) -> str | None:
    if p is None:
        return None
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return p.as_posix()


def _counts(results: list[dict]) -> dict:
    c: dict[str, int] = {"cases": len(results), "ok": 0, "bad": 0}
    for r in results:
        c[r["verdict"]] += 1
        c[r["status"]] = c.get(r["status"], 0) + 1
    return c


def _run_case(root: Path, workdir: Path, dut: str, config: str, top: str, case: str, tp: str,
              eff: dict, src: dict, defines: dict, params: dict) -> dict:
    gen = root / "build" / dut / config / "formal" / case
    prop = root / "tests" / dut / "formal" / f"{case}.sv"
    rec = {
        "dut": dut, "case": case, "tp": tp, "config": config,
        "mode": eff["mode"], "depth": eff["depth"], "engine": eff["engine"],
        "multiclock": eff["multiclock"], "timeout": eff["timeout"], "expect": eff["expect"],
        "expect_explicit": eff["expect_explicit"],
        "status": "error", "verdict": "bad", "reason": "", "seconds": 0.0, "rc": None,
        "sby_status": None, "asserts": [], "assumes": [], "covers": [],
        "traces": [], "failed": [], "reached": [], "unreached": [],
        "sby": _rel(root, gen / f"{case}.sby"), "harness": _rel(root, gen / "harness.sv"),
        "log": _rel(root, workdir / "logfile.txt"), "run_dir": _rel(root, workdir),
    }
    try:
        el = elab.precheck(gen, top, src, defines, params, [prop])
        mapping = elab.map_property(el, top, case, [prop])
        inv = elab.check_inventory(el, case)
        rec["asserts"], rec["assumes"], rec["covers"] = inv["assert"], inv["assume"], inv["cover"]
        need = "cover" if eff["mode"] == "cover" else "assert"
        if not inv[need]:
            rec["reason"] = f"property 里没有 {need}；零 {need} 会让 sby 平凡通过"
            return rec
        harness = gen / "harness.sv"
        harness.write_text(elab.harness_text(mapping))
        sby_file = gen / f"{case}.sby"
        sby_file.write_text(sby.sby_text(
            mode=eff["mode"], depth=eff["depth"], timeout=eff["timeout"],
            multiclock=eff["multiclock"], engine=eff["engine"],
            script=sby.script_lines(top, src, defines, params, [prop], harness)))
        parsed = sby.parse(sby.run(sby_file, workdir, eff["timeout"]), eff["mode"], workdir)
        rec.update(parsed)
        rec["traces"] = [_rel(root, Path(t)) for t in parsed["traces"]]
    except FlowError as e:
        rec["reason"] = str(e)
    rec["verdict"] = "ok" if rec["status"] == rec["expect"] else "bad"
    return rec


def run_formal(root: Path, project: dict, *, dut: str, config: str, cases: tuple[str, ...] = (),
               overrides: dict | None = None, jobs: int = 1, list_only: bool = False,
               strict: bool = False, out=print) -> dict:
    known = dict(plan.formal_cases(root, dut))
    if cases:
        missing = [c for c in cases if c not in known]
        if missing:
            raise FlowError(f"case {missing} 不是 testplan 里的 formal case；可选 {sorted(known)}")
        selected = [(c, known[c]) for c in cases]
    else:
        selected = list(known.items())

    if not selected:
        out(f"formal: testplan 里没有 formal case（dut {dut}）；"
            f"给 testpoint 加 method: formal 并登记 tests/{dut}/formal/ 下的 case")
        return {"list_only": True, "cases": []}

    settings = plan.load_settings(root, dut)
    eff = {c: plan.case_settings(settings, c, overrides or {}) for c, _ in selected}

    if list_only:
        for case, tp in selected:
            e = eff[case]
            out(f"{case} tp={tp} mode={e['mode']} depth={e['depth']} engine={e['engine']} "
                f"expect={e['expect']}")
        out(f"formal: {len(selected)} case(s) in "
            f"{settings['path'].relative_to(root).as_posix()}")
        return {"list_only": True, "cases": selected}

    versions = {name: verify("formal", name, strict) for name in TOOLS}
    src = elab.design_sources(root, resolve_designs(root, project))
    tb_cfg = load_tb_config(root, dut, config)
    conflicts = define_conflicts(tb_cfg["defines"], src["defines"])
    if conflicts:
        raise FlowError("define 冲突:\n  " + "\n  ".join(conflicts))
    defines: dict[str, str] = {}
    for repo_defs in src["defines"].values():
        defines.update(repo_defs)
    defines.update(tb_cfg["defines"])
    params = tb_cfg["params"]

    started = datetime.now()
    h = hashlib.sha256()
    for case, _ in selected:
        h.update(f"{case}|{config}|{eff[case]['mode']}|{eff[case]['depth']}\n".encode())
    h.update(__version__.encode())
    base = result_mod.results_root(root)
    run_id = f"{dut}_formal_{started.strftime('%Y%m%d')}_{h.hexdigest()[:6]}"
    rid, n = run_id, 1
    while (base / rid).exists():
        n += 1
        rid = f"{run_id}_r{n}"
    rd = base / rid
    rd.mkdir(parents=True)

    lock = threading.Lock()
    done = [0]

    def work(item: tuple[str, str]) -> dict:
        case, tp = item
        rec = _run_case(root, result_mod.case_dir(rd, dut, config, case), dut, config,
                        settings["top"], case, tp, eff[case], src, defines, params)
        with lock:
            done[0] += 1
            note = "" if rec["verdict"] == "ok" else f" (expect {rec['expect']})"
            out(f"[{done[0]}/{len(selected)}] {case} -> {rec['status'].upper()}{note} "
                f"{rec['seconds']}s")
        return rec

    workers = max(1, jobs)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(work, selected))

    finished = datetime.now()

    summary = {
        "run_id": rid, "dvstack_version": __version__,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": finished.isoformat(timespec="seconds"),
        "duration_s": round((finished - started).total_seconds(), 3),
        "dut": dut, "config": config, "top": settings["top"],
        "settings": _rel(root, settings["path"]),
        "toolchain": versions, "jobs_parallel": workers,
        "counts": _counts(results), "results": results,
        "run_dir": _rel(root, rd),
    }
    summary_path = result_mod.write_summary(rd, summary)
    result_mod.append_history(root, summary)
    report_path = rd / "report.md"
    report_path.write_text(result_mod.render_report(summary))

    c = summary["counts"]
    out(f"formal: {rid}: {c['ok']}/{c['cases']} ok, {c['bad']} bad ({summary['duration_s']}s)")
    out(f"  summary: {summary_path}")
    out(f"  report:  {report_path}")
    return summary
