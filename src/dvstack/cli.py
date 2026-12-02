import argparse
import sys
from pathlib import Path

import yaml

from . import __version__
from .init import init_project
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


def main(argv=None):
    parser = argparse.ArgumentParser(prog="dv", description="DvStack verification framework CLI")
    parser.add_argument("--version", action="version", version=f"dvstack {__version__}")
    parser.add_argument("--strict", action="store_true", help="toolchain mismatch is an error instead of a warning")
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="create a user verification repository from the project template")
    p_init.add_argument("path", help="directory to create (must not contain dv.toml)")
    p_init.add_argument("--dut", required=True, help="first DUT name, used for tb/tests/c_cases/<dut> directories")
    p_init.add_argument("--project", help="project name written to dv.toml (default: directory name)")

    sub.add_parser("sync", help="fetch components and design repositories (S6)")

    p_tp = sub.add_parser("testplan", help="validate and render testplan/<dut>_testplan.yaml")
    tp_sub = p_tp.add_subparsers(dest="tp_command", required=True)
    p_check = tp_sub.add_parser("check", help="run consistency rules against tests/, configs/ and testlists")
    p_check.add_argument("file", nargs="?", help="testplan yaml (default: testplan/*_testplan.yaml)")
    p_md = tp_sub.add_parser("md", help="render markdown view (derived, do not edit)")
    p_md.add_argument("file", nargs="?", help="testplan yaml (default: the only testplan/*_testplan.yaml)")
    p_md.add_argument("--out", help="write to file instead of stdout")

    args = parser.parse_args(argv)
    if args.command == "init":
        return init_project(args.path, dut=args.dut, project=args.project)
    if args.command == "sync":
        print("dv sync: not implemented yet (S6)", file=sys.stderr)
        return 2
    if args.command == "testplan":
        if args.tp_command == "check":
            return _cmd_testplan_check(args)
        return _cmd_testplan_md(args)
    parser.print_help()
    return 0
