import argparse
import sys
from pathlib import Path

import yaml

from . import __version__
from .flow import FlowError
from .flow.backends import get_backend
from .flow.build import build
from .flow.config import (LOCK_NAME, find_repo_root, load_lock, load_project, resolve_config,
                          resolve_dut)
from .flow.lint import lint_filelists, lint_structure
from .flow.run import open_wave, run as run_test, wave_path
from .flow.sync import sync
from .flow.toolchain import load_toolchain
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


def _designs_for_lint(root: Path, project: dict) -> list[dict]:
    if (root / LOCK_NAME).is_file():
        return load_lock(root).get("design", []) or []
    out = []
    for d in project.get("design") or []:
        if not d.get("path"):
            raise FlowError(f"design {d.get('name')} is not synced; run `dv sync`")
        out.append({"name": d["name"], "path": d["path"]})
    return out


def _cmd_sync(args):
    root, project = _repo()
    sync(root, project)
    return 0


def _cmd_lint(args):
    root, project = _repo()
    if args.target == "filelist":
        errors, _ = lint_filelists(root, _designs_for_lint(root, project))
        for e in errors:
            print(f"ERROR {e}")
        print("lint filelist: FAIL" if errors else "lint filelist: OK")
        return 1 if errors else 0
    dut = resolve_dut(project, args.dut)
    errors, warnings = lint_structure(root, dut, project["project"].get("duts", []))
    for w in warnings:
        print(f"WARN {w}")
    for e in errors:
        print(f"ERROR {e}")
    print("lint: FAIL" if errors else "lint: OK")
    return 1 if errors else 0


def _cmd_build(args):
    root, project = _repo()
    dut = resolve_dut(project, args.dut)
    config = resolve_config(root, dut, args.config)
    build(root, project, dut, config, args.strict)
    return 0


def _cmd_run(args):
    root, project = _repo()
    dut = resolve_dut(project, args.dut)
    config = resolve_config(root, dut, args.config)
    if args.build_only:
        build(root, project, dut, config, args.strict)
        return 0
    if not args.test:
        raise FlowError("dv run needs -t/--test (or --build-only)")
    res = run_test(root, project, dut, config, args.test, args.seed,
                   wave=args.wave, timeout=args.timeout, strict=args.strict)
    return 0 if res["status"] == "PASS" else 1


def _cmd_wave(args):
    root, project = _repo()
    if args.run_dir:
        backend = get_backend(project["project"]["sim"], load_toolchain())
        open_wave(project, backend.wave_file(Path(args.run_dir)))
        return 0
    if not args.test:
        raise FlowError("dv wave needs -t/--test (or --run-dir)")
    dut = resolve_dut(project, args.dut)
    config = resolve_config(root, dut, args.config)
    open_wave(project, wave_path(root, project, dut, config, args.test, args.seed))
    return 0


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
        junit=Path(args.junit) if args.junit else None, show_all=args.all)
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

    p_run = sub.add_parser("run", help="build then run one testcase")
    p_run.add_argument("-t", "--test")
    p_run.add_argument("--dut")
    p_run.add_argument("--config")
    p_run.add_argument("--seed", type=int, default=1)
    p_run.add_argument("--wave", action="store_true", help="dump waveform into the run directory")
    p_run.add_argument("--timeout", type=int, default=600, help="simulation timeout in seconds")
    p_run.add_argument("--build-only", action="store_true", help="compile without running")

    p_wave = sub.add_parser("wave", help="open the waveform of a previous run")
    p_wave.add_argument("-t", "--test")
    p_wave.add_argument("--dut")
    p_wave.add_argument("--config")
    p_wave.add_argument("--seed", type=int, default=1)
    p_wave.add_argument("--run-dir", help="run directory to open (e.g. from a regress report)")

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
        if args.command in ("sync", "lint", "build", "run", "wave", "regress"):
            return _flow(args)
    except FlowError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    parser.print_help()
    return 0
