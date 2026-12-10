import hashlib
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .. import __version__
from ..flow import FlowError
from ..flow.backends import get_backend
from ..flow.build import build
from ..flow.lint import lint_structure
from ..flow.run import simulate
from ..flow.toolchain import load_toolchain, verify
from . import report as report_mod
from . import result as result_mod
from . import triage
from .testlist import Job, expand, jobs_from_summary, load_testlist


def default_jobs() -> int:
    return max(1, min(8, os.cpu_count() or 1))


def make_run_id(dut: str, tier: str, tl_sha: str, jobs: list[Job]) -> str:
    h = hashlib.sha256(tl_sha.encode())
    for j in jobs:
        h.update(f"{j.test}|{j.config}|{j.seed}|{j.iteration}\n".encode())
    h.update(__version__.encode())
    return f"{dut}_{tier}_{datetime.now().strftime('%Y%m%d')}_{h.hexdigest()[:6]}"


def alloc_run_dir(root: Path, run_id: str) -> tuple[str, Path]:
    base = result_mod.results_root(root)
    rid, n = run_id, 1
    while (base / rid).exists():
        n += 1
        rid = f"{run_id}_r{n}"
    d = base / rid
    d.mkdir(parents=True)
    return rid, d


def job_dir(run_dir: Path, job: Job) -> Path:
    name = f"{job.test}_s{job.seed}"
    if job.iterations > 1:
        name += f"_i{job.iteration}"
    return run_dir / "runs" / job.dut / job.config / name


def _rel(root: Path, p: Path | None) -> str | None:
    return p.relative_to(root).as_posix() if p is not None else None


def _execute(root: Path, project: dict, job: Job, binary: Path, backend, run_dir: Path,
             wave: bool, wave_on_fail: bool, retry_all: bool, cov: bool = False) -> dict:
    rd = job_dir(run_dir, job)
    attempts = []
    res = None
    for _ in range(job.retries + 1):
        res = simulate(root, project, job.dut, job.config, job.test, job.seed,
                       binary, backend, rd, wave, job.timeout, cov)
        attempts.append({"kind": res["kind"], "rc": res["rc"], "seconds": res["seconds"]})
        if res["kind"] == job.expect:
            break
        if not retry_all and res["kind"] not in ("crash", "timeout"):
            break

    wave_file, nondet = res["wave"], False
    if wave_on_fail and not wave and res["kind"] != job.expect:
        wr = simulate(root, project, job.dut, job.config, job.test, job.seed,
                      binary, backend, rd / "wave", True, job.timeout)
        wave_file = wr["wave"]
        nondet = wr["kind"] != res["kind"]

    err = triage.first_error(res["log"].read_text(errors="replace"))
    verdict = "ok" if res["kind"] == job.expect else "bad"
    return {
        "dut": job.dut, "test": job.test, "tp": job.tp, "config": job.config,
        "seed": job.seed, "iteration": job.iteration, "iterations": job.iterations,
        "tags": list(job.tags), "expect": job.expect, "retries": job.retries,
        "timeout": job.timeout,
        "kind": res["kind"], "verdict": verdict,
        "rc": res["rc"], "timed_out": res["timed_out"], "reason": res["reason"],
        "attempts": attempts, "seconds": res["seconds"], "nondeterministic": nondet,
        "run_dir": _rel(root, rd), "log": _rel(root, res["log"]), "wave": _rel(root, wave_file),
        "coverage": _rel(root, res["coverage"]),
        "error_id": err["id"] if err else "", "error_msg": err["msg"] if err else "",
        "error_line": err["line"] if err else "",
        "cluster": triage.signature(res["kind"], err, res["reason"]) if verdict == "bad" else "",
    }


def _mark_nondeterministic(results: list[dict]) -> None:
    """同一 (test, config, seed) 的多次 iteration 结果不一致即非确定性。"""
    groups: dict[tuple, list[dict]] = {}
    for r in results:
        if r["iterations"] > 1:
            groups.setdefault((r["test"], r["config"], r["seed"]), []).append(r)
    for rs in groups.values():
        if len({r["kind"] for r in rs}) > 1:
            for r in rs:
                r["nondeterministic"] = True


def _counts(results: list[dict]) -> dict:
    c = {"jobs": len(results), "ok": 0, "bad": 0, "pass": 0, "fail": 0, "crash": 0, "timeout": 0}
    for r in results:
        c[r["verdict"]] += 1
        c[r["kind"]] += 1
    return c


def run_regression(root: Path, project: dict, testlist_path: Path | None, *, jobs: int | None = None,
                   tags: tuple[str, ...] = (), exclude_tags: tuple[str, ...] = (),
                   seed_base: int | None = None, retries: int | None = None,
                   retry_all: bool = False, timeout: int | None = None, wave: bool = False,
                   wave_on_fail: bool = False, only_failed: str | None = None,
                   strict: bool = False, list_only: bool = False, junit: Path | None = None,
                   show_all: bool = False, cov: bool = False, out=print) -> dict:
    if only_failed:
        prev = result_mod.load_summary(root, only_failed)
        job_list = jobs_from_summary(prev)
        if not job_list:
            raise FlowError(f"run {only_failed} has no failing job to rerun")
        if retries is not None or timeout is not None:
            job_list = [replace(j, retries=j.retries if retries is None else retries,
                                timeout=j.timeout if timeout is None else timeout)
                        for j in job_list]
        tl_info = prev["testlist"]
        dut, tier, tl_sha, tl_path = tl_info["dut"], tl_info["tier"], tl_info["sha256"], tl_info["path"]
        warnings: list[str] = []
    else:
        tl = load_testlist(testlist_path)
        job_list, warnings = expand(root, project, tl, tags=tags, exclude_tags=exclude_tags,
                                    seed_base=seed_base, retries=retries or 0,
                                    timeout=timeout or 600)
        dut, tier, tl_sha, tl_path = tl["data"]["dut"], tl["data"]["tier"], tl["sha256"], str(tl["path"])

    duts = project.get("project", {}).get("duts", [])
    if dut not in duts:
        raise FlowError(f"dut {dut!r} not in dv.toml project.duts {duts}")
    for w in warnings:
        out(f"warn: {w}")

    if list_only:
        for j in job_list:
            out(f"{j.label} tp={j.tp} expect={j.expect} tags={','.join(j.tags) or '-'}")
        out(f"regress: {len(job_list)} job(s) in {tl_path}")
        return {"list_only": True, "jobs": job_list}

    errs, warns = lint_structure(root, dut, duts)
    for w in warns:
        out(f"warn: {w}")
    if errs:
        raise FlowError("lint failed:\n  " + "\n  ".join(errs))

    backend = get_backend(project["project"]["sim"], load_toolchain())
    sim_version = verify(backend.tool_group, backend.name, strict)
    binaries = {}
    for cfg in sorted({j.config for j in job_list}):
        out(f"regress: build {dut}/{cfg}" + (" (coverage)" if cov else ""))
        binaries[cfg] = build(root, project, dut, cfg, strict, cov)

    run_id, rd = alloc_run_dir(root, make_run_id(dut, tier, tl_sha, job_list))
    started = datetime.now()
    lock = threading.Lock()
    done = [0]
    workers = jobs or default_jobs()

    def work(job: Job) -> dict:
        r = _execute(root, project, job, binaries[job.config], backend, rd,
                     wave, wave_on_fail, retry_all, cov)
        with lock:
            done[0] += 1
            note = " (expected fail)" if job.expect == "fail" else ""
            out(f"[{done[0]}/{len(job_list)}] {job.label} -> {r['kind'].upper()}{note} {r['seconds']}s")
        return r

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(work, job_list))
    _mark_nondeterministic(results)

    finished = datetime.now()
    summary = {
        "run_id": run_id, "dvstack_version": __version__,
        "started_at": started.isoformat(timespec="seconds"),
        "finished_at": finished.isoformat(timespec="seconds"),
        "duration_s": round((finished - started).total_seconds(), 3),
        "testlist": {"path": tl_path, "sha256": tl_sha, "dut": dut, "tier": tier},
        "toolchain": {"sim": backend.name, "version": sim_version},
        "jobs_parallel": workers,
        "counts": _counts(results),
        "clusters": triage.cluster(results),
        "results": results,
        "run_dir": _rel(root, rd),
    }
    summary_path = result_mod.write_summary(rd, summary)
    result_mod.append_history(root, summary)
    report_path = rd / "report.md"
    report_path.write_text(report_mod.render_report(summary, show_all))
    if junit is not None:
        out(f"regress: junit {result_mod.write_junit(junit, summary)}")

    c = summary["counts"]
    out(f"regress: {run_id}: {c['ok']}/{c['jobs']} ok, {c['bad']} bad ({summary['duration_s']}s)")
    out(f"  summary: {summary_path}")
    out(f"  report:  {report_path}")
    return summary
