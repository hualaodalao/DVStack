"""signoff/<dut>.yaml：签核门禁的开关、回归 tier 与 waiver 清单。"""
from datetime import date, datetime
from pathlib import Path

import yaml

from ..flow import FlowError

GATES = ("regress", "coverage", "formal", "review")
TIERS = ("smoke", "nightly", "weekend")
DEFAULT_TIER = "nightly"
SETTING_KEYS = {"tier", "gates", "waivers"}
WAIVER_REQUIRED = ("id", "gate", "item", "reason", "owner", "approved_by", "expires")
WAIVER_KEYS = set(WAIVER_REQUIRED) | {"ticket"}


def settings_path(root: Path, dut: str) -> Path:
    return root / "signoff" / f"{dut}.yaml"


def _expires(rel: str, wid: str, raw) -> str:
    if isinstance(raw, datetime):
        raw = raw.date()
    if isinstance(raw, date):
        return raw.isoformat()
    if isinstance(raw, str):
        try:
            return date.fromisoformat(raw).isoformat()
        except ValueError:
            pass
    raise FlowError(f"{rel}: waivers[{wid}].expires 必须是 YYYY-MM-DD，got {raw!r}")


def _waiver(rel: str, idx: int, raw) -> dict:
    if not isinstance(raw, dict):
        raise FlowError(f"{rel}: waivers[{idx}] 必须是映射")
    unknown = sorted(set(raw) - WAIVER_KEYS)
    if unknown:
        raise FlowError(f"{rel}: waivers[{idx}] 有未知键 {unknown}（允许 {sorted(WAIVER_KEYS)}）")
    out: dict = {}
    for k in WAIVER_REQUIRED:
        if k == "expires":
            continue
        v = raw.get(k)
        if not isinstance(v, str) or not v.strip():
            raise FlowError(f"{rel}: waivers[{idx}].{k} 必填且非空")
        out[k] = v.strip()
    if out["gate"] not in GATES:
        raise FlowError(f"{rel}: waivers[{out['id']}].gate 必须是 {GATES} 之一，got {out['gate']!r}")
    if "expires" not in raw:
        raise FlowError(f"{rel}: waivers[{out['id']}].expires 必填（YYYY-MM-DD）")
    out["expires"] = _expires(rel, out["id"], raw["expires"])
    ticket = raw.get("ticket")
    if ticket is not None:
        if not isinstance(ticket, str) or not ticket.strip():
            raise FlowError(f"{rel}: waivers[{out['id']}].ticket 必须是非空字符串")
        out["ticket"] = ticket.strip()
    return out


def load_settings(root: Path, dut: str) -> dict:
    path = settings_path(root, dut)
    rel = path.relative_to(root).as_posix()
    if not path.is_file():
        return {"path": None, "tier": DEFAULT_TIER, "gates": list(GATES), "waivers": []}
    data = yaml.safe_load(path.read_text()) or {}
    if not isinstance(data, dict):
        raise FlowError(f"{rel}: 顶层必须是映射")
    unknown = sorted(set(data) - SETTING_KEYS)
    if unknown:
        raise FlowError(f"{rel}: 未知键 {unknown}（允许 {sorted(SETTING_KEYS)}）")

    tier = data.get("tier") or DEFAULT_TIER
    if tier not in TIERS:
        raise FlowError(f"{rel}: tier 必须是 {TIERS} 之一，got {tier!r}")

    raw_gates = data.get("gates")
    if raw_gates is None:
        gates = list(GATES)
    else:
        if (not isinstance(raw_gates, list) or not raw_gates
                or any(g not in GATES for g in raw_gates)):
            raise FlowError(f"{rel}: gates 必须是非空列表，元素取自 {GATES}")
        gates = [g for g in GATES if g in raw_gates]

    raw_waivers = data.get("waivers") or []
    if not isinstance(raw_waivers, list):
        raise FlowError(f"{rel}: waivers 必须是列表")
    waivers: list[dict] = []
    seen: set[str] = set()
    for i, raw in enumerate(raw_waivers):
        w = _waiver(rel, i, raw)
        if w["id"] in seen:
            raise FlowError(f"{rel}: waiver id 重复 {w['id']!r}")
        seen.add(w["id"])
        waivers.append(w)
    return {"path": path, "tier": tier, "gates": gates, "waivers": waivers}
