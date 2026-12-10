import tomllib
from pathlib import Path

import yaml

from . import FlowError

PKG_DIR = Path(__file__).resolve().parents[1]
LOCK_NAME = "dv.lock"


def find_repo_root(start: Path | None = None) -> Path:
    cur = (start or Path.cwd()).resolve()
    for d in [cur, *cur.parents]:
        if (d / "dv.toml").is_file():
            return d
    raise FlowError("dv.toml not found; run inside a user repo")


def load_project(root: Path) -> dict:
    with (root / "dv.toml").open("rb") as fh:
        return tomllib.load(fh)


def load_lock(root: Path) -> dict:
    path = root / LOCK_NAME
    if not path.is_file():
        raise FlowError(f"{LOCK_NAME} not found; run `dv sync` first")
    with path.open("rb") as fh:
        return tomllib.load(fh)


def resolve_dut(project: dict, dut: str | None) -> str:
    duts = project.get("project", {}).get("duts", [])
    if dut:
        if dut not in duts:
            raise FlowError(f"--dut {dut} not in dv.toml project.duts {duts}")
        return dut
    if len(duts) == 1:
        return duts[0]
    raise FlowError(f"--dut required; dv.toml project.duts = {duts}")


def resolve_designs(root: Path, project: dict) -> list[dict]:
    """design 列表：优先 dv.lock（dv sync 的结果），否则用 dv.toml 里的本地 path。"""
    if (root / LOCK_NAME).is_file():
        return load_lock(root).get("design", []) or []
    out = []
    for d in project.get("design") or []:
        if not d.get("path"):
            raise FlowError(f"design {d.get('name')} is not synced; run `dv sync`")
        out.append({"name": d["name"], "path": d["path"]})
    return out


def list_configs(root: Path, dut: str) -> list[str]:
    return sorted(p.stem for p in (root / "tb" / dut / "configs").glob("*.yaml"))


def resolve_config(root: Path, dut: str, config: str | None) -> str:
    cfgs = list_configs(root, dut)
    if config:
        if config not in cfgs:
            raise FlowError(f"--config {config} not found in tb/{dut}/configs {cfgs}")
        return config
    if not cfgs:
        return "default"
    if len(cfgs) == 1:
        return cfgs[0]
    raise FlowError(f"--config required; tb/{dut}/configs has {cfgs}")


def load_tb_config(root: Path, dut: str, name: str) -> dict:
    path = root / "tb" / dut / "configs" / f"{name}.yaml"
    if not path.is_file():
        if name == "default":
            return {"name": "default", "defines": {}, "params": {}, "plusargs": {}}
        raise FlowError(f"tb config not found: {path}")
    data = yaml.safe_load(path.read_text()) or {}
    return {
        "name": data.get("name", name),
        "defines": dict(data.get("defines") or {}),
        "params": dict(data.get("params") or {}),
        "plusargs": dict(data.get("plusargs") or {}),
        "clk_ns": data.get("clk_ns"),
        "rst_ns": data.get("rst_ns"),
    }


def plusarg_value(v) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return repr(v) if isinstance(v, float) else str(v)
    return str(v)


def design_filelist(repo_dir: Path, name: str) -> Path:
    return repo_dir / "filelists" / f"{name}.dv.f"
