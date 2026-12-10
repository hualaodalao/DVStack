import re
from pathlib import Path

import yaml

from ..flow import FlowError
from ..testplan import CASE_RE

MODES = ("bmc", "prove", "cover")
ENGINES = ("smtbmc", "pdr")
STATUSES = ("proved", "bounded_pass", "cex", "cover_reached", "cover_unreached",
            "unknown", "timeout", "error")
DEFAULTS = {"mode": "bmc", "depth": 20, "timeout": 600, "engine": "smtbmc", "multiclock": False}
EXPECT_BY_MODE = {"bmc": "bounded_pass", "prove": "proved", "cover": "cover_reached"}
CASE_KEYS = set(DEFAULTS) | {"expect"}
SETTING_KEYS = {"top", "defaults", "cases"}


def settings_path(root: Path, dut: str) -> Path:
    return root / "formal" / f"{dut}.yaml"


def _norm(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _clean(rel: str, where: str, raw) -> dict:
    if not isinstance(raw, dict):
        raise FlowError(f"{rel}: {where} 必须是映射")
    unknown = sorted(set(raw) - CASE_KEYS)
    if unknown:
        raise FlowError(f"{rel}: {where} 有未知键 {unknown}（允许 {sorted(CASE_KEYS)}）")
    out = {}
    for k, v in raw.items():
        if k == "mode" and v not in MODES:
            raise FlowError(f"{rel}: {where}.mode 必须是 {MODES} 之一，got {v!r}")
        if k == "engine" and v not in ENGINES:
            raise FlowError(f"{rel}: {where}.engine 必须是 {ENGINES} 之一，got {v!r}")
        if k == "expect" and v not in STATUSES:
            raise FlowError(f"{rel}: {where}.expect 必须是 {STATUSES} 之一，got {v!r}")
        if k in ("depth", "timeout") and (isinstance(v, bool) or not isinstance(v, int) or v < 1):
            raise FlowError(f"{rel}: {where}.{k} 必须是正整数，got {v!r}")
        if k == "multiclock" and not isinstance(v, bool):
            raise FlowError(f"{rel}: {where}.multiclock 必须是布尔值，got {v!r}")
        out[k] = v
    return out


def load_settings(root: Path, dut: str) -> dict:
    path = settings_path(root, dut)
    rel = path.relative_to(root).as_posix()
    if not path.is_file():
        raise FlowError(f"{rel} not found; 它给出 DUT 顶层模块名 `top:` 与 formal 默认设置")
    data = yaml.safe_load(path.read_text()) or {}
    unknown = sorted(set(data) - SETTING_KEYS)
    if unknown:
        raise FlowError(f"{rel}: 未知键 {unknown}（允许 {sorted(SETTING_KEYS)}）")
    top = data.get("top")
    if not top:
        raise FlowError(f"{rel}: `top` 必填（DUT 顶层模块名；formal 只编 design + property）")
    defaults = dict(DEFAULTS)
    defaults.update(_clean(rel, "defaults", data.get("defaults") or {}))
    cases = {}
    for name, raw in (data.get("cases") or {}).items():
        m = CASE_RE.match(name)
        if not m or m["kind"] != "formal":
            raise FlowError(f"{rel}: cases.{name} 不是 formal case 名"
                            f"（应为 <dut>_tp<nn>_<mm>_formal_<idx>）")
        cases[name] = _clean(rel, f"cases.{name}", raw or {})
    return {"path": path, "top": top, "defaults": defaults, "cases": cases}


def case_settings(settings: dict, case: str, overrides: dict) -> dict:
    case_cfg = settings["cases"].get(case, {})
    eff = dict(settings["defaults"])
    eff.update(case_cfg)
    eff.update({k: v for k, v in overrides.items() if v is not None})
    eff["expect"] = eff.get("expect") or EXPECT_BY_MODE[eff["mode"]]
    # 门禁要区分"用户写明的 expect"与"按 mode 缺省"：bounded_pass 只有前者才算已声明。
    eff["expect_explicit"] = "expect" in case_cfg or overrides.get("expect") is not None
    if eff["engine"] == "pdr" and eff["mode"] != "prove":
        raise FlowError(f"{case}: engine pdr 只用于 mode prove")
    return eff


def formal_cases(root: Path, dut: str) -> list[tuple[str, str]]:
    """testplan 里 method 含 formal 的 testpoint 的 case，返回 [(case, testpoint id)]。"""
    path = root / "testplan" / f"{dut}_testplan.yaml"
    if not path.is_file():
        raise FlowError(f"{path.relative_to(root).as_posix()} not found; testplan 是 case 的唯一真源")
    plan = yaml.safe_load(path.read_text()) or {}
    out: dict[str, str] = {}
    for feat in plan.get("features", []) or []:
        for tp in feat.get("testpoints", []) or []:
            if "formal" not in _norm(tp.get("method")):
                continue
            tid = tp.get("id", "")
            for c in _norm(tp.get("cases")):
                m = CASE_RE.match(c)
                if not m or m["kind"] != "formal":
                    raise FlowError(f"{tid}: case '{c}' 不是 formal case")
                f = root / "tests" / dut / "formal" / f"{c}.sv"
                if not f.is_file():
                    raise FlowError(f"{tid}: case file missing {f.relative_to(root).as_posix()}")
                out.setdefault(c, tid)
    return list(out.items())
