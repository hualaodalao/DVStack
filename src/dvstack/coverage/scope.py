"""coverage/<dut>.yaml 读取与 scope 分类：哪些文件算签核对象。"""
import re
from pathlib import Path

import yaml

from ..flow import FlowError
from ..flow.config import design_filelist, load_lock, resolve_designs
from ..flow.filelist import UVM_LIB_DIR, component_filelists, rewrite_filelist

SCOPES = ("design", "tb", "components")
SETTING_KEYS = {"scope", "exclude", "thresholds"}
THRESHOLD_KEYS = ("line", "toggle", "branch", "expr", "functional")
NEVER_IN_SCOPE = ("uvm", "uvm_lib")


def settings_path(root: Path, dut: str) -> Path:
    return root / "coverage" / f"{dut}.yaml"


def _thresholds(rel: str, raw) -> dict:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise FlowError(f"{rel}: thresholds 必须是映射")
    unknown = sorted(set(raw) - set(THRESHOLD_KEYS))
    if unknown:
        raise FlowError(f"{rel}: thresholds 未知键 {unknown}（允许 {list(THRESHOLD_KEYS)}）")
    out = {}
    for k in THRESHOLD_KEYS:
        v = raw.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float))
                              or not 0 <= v <= 100):
            raise FlowError(f"{rel}: thresholds.{k} 必须是 0..100 的数或 null，got {v!r}")
        out[k] = v
    if out["functional"] is None:
        out["functional"] = 100
    return out


def load_settings(root: Path, dut: str) -> dict:
    path = settings_path(root, dut)
    rel = path.relative_to(root).as_posix()
    if not path.is_file():
        return {"path": None, "configured": False, "scope": ["design"], "exclude": [],
                "thresholds": _thresholds(rel, None)}
    data = yaml.safe_load(path.read_text()) or {}
    if not isinstance(data, dict):
        raise FlowError(f"{rel}: 必须是映射")
    unknown = sorted(set(data) - SETTING_KEYS)
    if unknown:
        raise FlowError(f"{rel}: 未知键 {unknown}（允许 {sorted(SETTING_KEYS)}）")

    scope = data.get("scope") or ["design"]
    if (not isinstance(scope, list) or not scope
            or any(s not in SCOPES for s in scope)):
        raise FlowError(f"{rel}: scope 必须是 {list(SCOPES)} 的非空子集，got {scope!r}")

    exclude = data.get("exclude") or []
    if not isinstance(exclude, list) or not all(isinstance(x, str) for x in exclude):
        raise FlowError(f"{rel}: exclude 必须是字符串正则列表")
    for x in exclude:
        try:
            re.compile(x)
        except re.error as e:
            raise FlowError(f"{rel}: exclude 正则 {x!r} 无法编译: {e}") from e

    return {"path": path, "configured": True, "scope": list(scope), "exclude": list(exclude),
            "thresholds": _thresholds(rel, data.get("thresholds"))}


def categories(root: Path, project: dict) -> dict:
    """源文件 → 类别。design/components 按 filelist 展开，tb/tests/uvm 按目录前缀。"""
    lock = load_lock(root) if (root / "dv.lock").is_file() else {}

    exact: dict[str, str] = {}
    prefix: list[tuple[Path, str]] = []
    uvm = lock.get("uvm") or {}
    if uvm.get("path"):
        prefix.append(((root / uvm["path"]).resolve(), "uvm"))
    prefix.append((UVM_LIB_DIR.resolve(), "uvm_lib"))
    for fl in component_filelists(root, lock):
        if fl.is_file():
            for f in rewrite_filelist(fl, fl.parent)[1]:
                exact[str(Path(f).resolve())] = "components"
    for d in resolve_designs(root, project):
        base = root / d["path"]
        fl = design_filelist(base, d["name"])
        if fl.is_file():
            for f in rewrite_filelist(fl, base)[1]:
                exact[str(Path(f).resolve())] = "design"
    prefix.append(((root / "tb").resolve(), "tb"))
    prefix.append(((root / "tests").resolve(), "tests"))
    return {"exact": exact, "prefix": prefix}


def classify(file_value: str, root: Path, cats: dict) -> str:
    if not file_value:
        return "other"
    p = Path(file_value)
    if not p.is_absolute():
        p = root / p
    s = str(p.resolve())
    if s in cats["exact"]:
        return cats["exact"][s]
    for pre, name in cats["prefix"]:
        if p.resolve().is_relative_to(pre):
            return name
    return "other"


def in_scope(category: str, settings: dict) -> bool:
    if category in NEVER_IN_SCOPE:
        return False
    return category in settings["scope"]


def excluded(file_value: str, settings: dict) -> bool:
    return any(re.search(x, file_value) for x in settings["exclude"])
