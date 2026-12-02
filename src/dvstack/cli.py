import argparse
import sys

from . import __version__
from .init import init_project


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

    args = parser.parse_args(argv)
    if args.command == "init":
        return init_project(args.path, dut=args.dut, project=args.project)
    if args.command == "sync":
        print("dv sync: not implemented yet (S6)", file=sys.stderr)
        return 2
    parser.print_help()
    return 0
