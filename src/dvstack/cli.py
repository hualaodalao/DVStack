import argparse
import sys
from pathlib import Path

import yaml

from . import __version__
from .coverage import run_coverage
from .flow import FlowError
from .flow.backends import get_backend
from .flow.build import build
from .flow.config import (find_repo_root, load_project, resolve_config, resolve_designs,
                          resolve_dut)
from .flow.lint import lint_c_cases, lint_filelists, lint_structure, lock_components
from .flow.run import open_wave, run as run_test, wave_path
from .flow.sync import sync
from .flow.toolchain import load_toolchain
from .formal import run_formal
from .gate import run_gate
from .init import init_project
from .regress.runner import default_jobs, run_regression
from .testplan import check_testplan, load_repo, render_markdown


def _testplan_files(args):
    if args.file:
        return [Path(args.file)]
    files = sorted(Path.cwd().glob("testplan/*_testplan.yaml"))
    if not files:
        sys.exit("no testplan/*_testplan.yaml found; pass a file path")
    return files


def _cmd_testplan_check(args):
    root = Path.cwd()
    if not (root / "dv.toml").is_file():
        sys.exit("dv.toml not found; run inside a user repo")
    repo = load_repo(root)
    failed = False
    for f in _testplan_files(args):
        errors, warnings = check_testplan(root, f, repo)
        for w in warnings:
            print(f"WARN {f.name}: {w}")
        for e in errors:
            print(f"ERROR {f.name}: {e}")
        failed = failed or bool(errors)
    print("testplan check: FAIL" if failed else "testplan check: OK")
    return 1 if failed else 0


def _cmd_testplan_md(args):
    files = _testplan_files(args)
    if len(files) > 1:
        sys.exit("multiple testplans found; pass one file path")
    text = render_markdown(yaml.safe_load(files[0].read_text()))
    if args.out:
        Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)
    return 0


def _repo() -> tuple[Path, dict]:
    root = find_repo_root()
    return root, load_project(root)


def _cmd_sync(args):
    root, project = _repo()
    sync(root, project)
    return 0


def _cmd_lint(args):
    root, project = _repo()
    if args.target == "filelist":
        errors, _ = lint_filelists(root, resolve_designs(root, project), lock_components(root))
        for e in errors:
            print(f"ERROR {e}")
        print("lint filelist: FAIL" if errors else "lint filelist: OK")
        return 1 if errors else 0
    dut = resolve_dut(project, args.dut)
    errors, warnings = lint_structure(root, dut, project["project"].get("duts", []))
    c_errors, c_warnings = lint_c_cases(root, dut)
    errors += c_errors
    warnings += c_warnings
    for w in warnings:
        print(f"WARN {w}")
    for e in errors:
        print(f"ERROR {e}")
    print("lint: FAIL" if errors else "lint: OK")
    return 1 if errors else 0


def _cov(args, project: dict) -> bool:
    return bool(args.cov or (project.get("coverage") or {}).get("enabled"))


def _cmd_build(args):
    root, project = _repo()
    dut = resolve_dut(project, args.dut)
    config = resolve_config(root, dut, args.config)
    build(root, project, dut, config, args.strict, _cov(args, project))
    return 0


def _cmd_run(args):
    root, project = _repo()
    dut = resolve_dut(project, args.dut)
    config = resolve_config(root, dut, args.config)
    cov = _cov(args, project)
    if args.build_only:
        build(root, project, dut, config, args.strict, cov)
        return 0
    if not args.test:
        raise FlowError("dv run needs -t/--test (or --build-only)")
    res = run_test(root, project, dut, config, args.test, args.seed,
                   wave=args.wave, timeout=args.timeout, strict=args.strict, cov=cov)
    return 0 if res["status"] == "PASS" else 1


def _cmd_wave(args):
    root, project = _repo()
    if args.file:
        open_wave(project, Path(args.file))
        return 0
    if args.run_dir:
        backend = get_backend(project["project"]["sim"], load_toolchain())
        open_wave(project, backend.wave_file(Path(args.run_dir)))
        return 0
    if not args.test:
        raise FlowError("dv wave needs -t/--test (or --run-dir / --file)")
    dut = resolve_dut(project, args.dut)
    config = resolve_config(root, dut, args.config)
    open_wave(project, wave_path(root, project, dut, config, args.test, args.seed))


def _cmd_formal(args):
    root, project = _repo()
    dut = resolve_dut(project, args.dut)
    config = resolve_config(root, dut, args.config)
    overrides = {"mode": args.mode, "depth": args.depth, "timeout": args.timeout,
                 "engine": args.engine, "multiclock": True if args.multiclock else None}
    summary = run_formal(root, project, dut=dut, config=config, cases=tuple(args.test or ()),
                         overrides=overrides, jobs=args.jobs, list_only=args.list,
                         strict=args.strict)
    if summary.get("list_only"):
        return 0
    return 0 if summary["counts"]["bad"] == 0 else 1


def _cmd_coverage(args):
    root, project = _repo()
    summary = run_coverage(root, project, dut=args.dut, config=args.config,
                           run_id=args.run_id, dats=tuple(args.dat or ()),
                           all_configs=args.all_configs, annotate=args.annotate,
                           list_only=args.list)
    if summary.get("list_only"):
        return 0
    return 0 if summary["verdict"] == "pass" else 1


def _cmd_gate(args):
    root, project = _repo()
    summary = run_gate(root, project, dut=args.dut, tier=args.tier, regress=args.regress,
                       formal=args.formal, coverage=args.coverage, list_only=args.list)
    if summary.get("list_only"):
        return 0
    return 0 if summary["verdict"] == "pass" else 1


def _tag_list(value: str | None) -> tuple[str, ...]:
    return tuple(t.strip() for t in (value or "").split(",") if t.strip())


def _cmd_regress(args):
    root, project = _repo()
    testlist = Path(args.testlist) if args.testlist else None
    if testlist is None and not args.only_failed:
        dut = resolve_dut(project, args.dut)
        testlist = root / "regress" / "testlists" / f"{dut}_smoke.yaml"
    summary = run_regression(
        root, project, testlist,
        jobs=args.jobs, tags=_tag_list(args.tag), exclude_tags=_tag_list(args.exclude_tag),
        seed_base=args.seed_base, retries=args.retries, retry_all=args.retry_all,
        timeout=args.timeout, wave=args.wave, wave_on_fail=args.wave_on_fail,
        only_failed=args.only_failed, strict=args.strict, list_only=args.list,
        junit=Path(args.junit) if args.junit else None, show_all=args.all,
        cov=_cov(args, project))
    if summary.get("list_only"):
        return 0
    return 0 if summary["counts"]["bad"] == 0 else 1


def _flow(args) -> int:
    if args.command == "sync":
        return _cmd_sync(args)
    if args.command == "lint":
        return _cmd_lint(args)
    if args.command == "build":
        return _cmd_build(args)
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "regress":
        return _cmd_regress(args)
    if args.command == "formal":
        return _cmd_formal(args)
    if args.command == "coverage":
        return _cmd_coverage(args)
    if args.command == "gate":
        return _cmd_gate(args)
    return _cmd_wave(args)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="dv", description="DvStack verification framework CLI")
    parser.add_argument("--version", action="version", version=f"dvstack {__version__}")
    parser.add_argument("--strict", action="store_true", help="toolchain mismatch is an error instead of a warning")
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="create a user verification repository from the project template")
    p_init.add_argument("path", help="directory to create (must not contain dv.toml)")
    p_init.add_argument("--dut", required=True, help="first DUT name, used for tb/tests/c_cases/<dut> directories")
    p_init.add_argument("--project", help="project name written to dv.toml (default: directory name)")

    sub.add_parser("sync", help="fetch components, design repositories and UVM source; write dv.lock")

    p_lint = sub.add_parser("lint", help="structural checks on user tb/tests code")
    p_lint.add_argument("target", nargs="?", default="structure", choices=["structure", "filelist"],
                        help="structure (default) or filelist (design repo contract)")
    p_lint.add_argument("--dut")

    p_build = sub.add_parser("build", help="lint, merge filelists and compile")
    p_build.add_argument("--dut")
    p_build.add_argument("--config")
    p_build.add_argument("--cov", action="store_true", help="compile the coverage variant")

    p_run = sub.add_parser("run", help="build then run one testcase")
    p_run.add_argument("-t", "--test")
    p_run.add_argument("--dut")
    p_run.add_argument("--config")
    p_run.add_argument("--seed", type=int, default=1)
    p_run.add_argument("--wave", action="store_true", help="dump waveform into the run directory")
    p_run.add_argument("--cov", action="store_true", help="collect coverage into the run directory")
    p_run.add_argument("--timeout", type=int, default=600, help="simulation timeout in seconds")
    p_run.add_argument("--build-only", action="store_true", help="compile without running")

    p_wave = sub.add_parser("wave", help="open the waveform of a previous run")
    p_wave.add_argument("-t", "--test")
    p_wave.add_argument("--dut")
    p_wave.add_argument("--config")
    p_wave.add_argument("--seed", type=int, default=1)
    p_wave.add_argument("--run-dir", help="run directory to open (e.g. from a regress report)")
    p_wave.add_argument("--file", help="waveform file to open (e.g. a formal counterexample trace)")

    p_formal = sub.add_parser("formal", help="run formal properties with sby: testplan formal cases")
    p_formal.add_argument("-t", "--test", action="append", help="formal case (repeatable)")
    p_formal.add_argument("--dut")
    p_formal.add_argument("--config")
    p_formal.add_argument("--mode", choices=["bmc", "prove", "cover"],
                          help="override formal/<dut>.yaml (default bmc)")
    p_formal.add_argument("--depth", type=int, help="override depth")
    p_formal.add_argument("--timeout", type=int, help="per case timeout in seconds")
    p_formal.add_argument("--engine", choices=["smtbmc", "pdr"], help="override engine")
    p_formal.add_argument("--multiclock", action="store_true", help="enable sby multiclock")
    p_formal.add_argument("--jobs", type=int, default=1, help="parallel cases (default 1)")
    p_formal.add_argument("--list", action="store_true", help="print the expanded case list and exit")

    p_reg = sub.add_parser("regress", help="run a testlist: parallel regression + triage report")
    p_reg.add_argument("-l", "--testlist", help="testlist yaml (default: regress/testlists/<dut>_smoke.yaml)")
    p_reg.add_argument("--dut")
    p_reg.add_argument("--tag", help="comma separated tags; keep jobs matching any")
    p_reg.add_argument("--exclude-tag", help="comma separated tags to drop")
    p_reg.add_argument("--jobs", type=int, default=default_jobs())
    p_reg.add_argument("--retries", type=int, help="retry crash/timeout jobs (default 0)")
    p_reg.add_argument("--retry-all", action="store_true", help="also retry real FAIL jobs")
    p_reg.add_argument("--seed-base", type=int, help="override defaults.seed_base")
    p_reg.add_argument("--timeout", type=int, help="per job timeout in seconds (default 600)")
    p_reg.add_argument("--wave", action="store_true", help="dump waveform for every job")
    p_reg.add_argument("--wave-on-fail", action="store_true", help="re-run failing jobs with waveform")
    p_reg.add_argument("--only-failed", help="re-run only the bad jobs of a previous run id")
    p_reg.add_argument("--list", action="store_true", help="print the expanded job list and exit")
    p_reg.add_argument("--junit", help="also write a JUnit XML file")
    p_reg.add_argument("--all", action="store_true", help="report.md lists every job, not only bad ones")
    p_reg.add_argument("--cov", action="store_true", help="collect coverage.dat per job")

    p_cov = sub.add_parser("coverage", help="merge coverage dat, check thresholds and testplan gaps")
    p_cov.add_argument("--dut")
    p_cov.add_argument("--config")
    p_cov.add_argument("--run-id", help="regress run id to merge (default: latest run with coverage)")
    p_cov.add_argument("--dat", action="append", help="coverage dat file (repeatable)")
    p_cov.add_argument("--all-configs", action="store_true", help="merge across configs")
    p_cov.add_argument("--annotate", action="store_true", help="also write annotate/ from scoped.dat")
    p_cov.add_argument("--list", action="store_true", help="print the dat files to merge and exit")

    p_gate = sub.add_parser("gate", help="signoff gate: check regress/coverage/formal/review results")
    p_gate.add_argument("--dut")
    p_gate.add_argument("--tier", choices=["smoke", "nightly", "weekend"],
                        help="regress tier to check (default: signoff/<dut>.yaml, else nightly)")
    p_gate.add_argument("--regress", help="regress run id (default: latest run of the tier)")
    p_gate.add_argument("--formal", help="formal run id (default: latest)")
    p_gate.add_argument("--coverage", help="coverage run id (default: latest)")
    p_gate.add_argument("--list", action="store_true",
                        help="print data sources and check items without writing results")

    p_tp = sub.add_parser("testplan", help="validate and render testplan/<dut>_testplan.yaml")
    tp_sub = p_tp.add_subparsers(dest="tp_command", required=True)
    p_check = tp_sub.add_parser("check", help="run consistency rules against tests/, configs/ and testlists")
    p_check.add_argument("file", nargs="?", help="testplan yaml (default: testplan/*_testplan.yaml)")
    p_md = tp_sub.add_parser("md", help="render markdown view (derived, do not edit)")
    p_md.add_argument("file", nargs="?", help="testplan yaml (default: the only testplan/*_testplan.yaml)")
    p_md.add_argument("--out", help="write to file instead of stdout")

    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            return init_project(args.path, dut=args.dut, project=args.project)
        if args.command == "testplan":
            if args.tp_command == "check":
                return _cmd_testplan_check(args)
            return _cmd_testplan_md(args)
        if args.command in ("sync", "lint", "build", "run", "wave", "regress", "formal",
                            "coverage", "gate"):
            return _flow(args)
    except FlowError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    parser.print_help()
    return 0
