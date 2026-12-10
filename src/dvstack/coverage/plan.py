"""functional coverage 点与 testplan `coverage:` 条目对账：命中、缺口、未登记。"""
from dataclasses import dataclass
from pathlib import Path

import yaml

from ..flow import FlowError
from .dat import Point

ANON_PREFIX = "__vlAnonCG_"


@dataclass
class Bin:
    group: str
    coverpoint: str
    name: str
    count: int
    file: str
    line: str


def declared(root: Path, dut: str) -> list[tuple[str, str]]:
    """testplan 里登记的 coverage 条目：[(testpoint id, entry)]。"""
    path = root / "testplan" / f"{dut}_testplan.yaml"
    if not path.is_file():
        raise FlowError(f"{path.relative_to(root).as_posix()} not found; "
                        f"testplan 是 coverage 条目的唯一真源")
    plan = yaml.safe_load(path.read_text()) or {}
    out: list[tuple[str, str]] = []
    for feat in plan.get("features", []) or []:
        for tp in feat.get("testpoints", []) or []:
            cov = tp.get("coverage")
            entries = cov if isinstance(cov, list) else ([cov] if cov else [])
            out += [(tp.get("id", ""), str(e)) for e in entries]
    return out


def _strip_anon(seg: str) -> str:
    return seg[len(ANON_PREFIX):] if seg.startswith(ANON_PREFIX) else seg


def functional_key(p: Point) -> tuple[str, str, str] | None:
    """点 → (covergroup, coverpoint, bin)；非 functional 点返回 None。

    class 内 covergroup 的名字被 Verilator 改写成 `__vlAnonCG_<name>`；带 per_instance
    时 `h` 可能带实例层次前缀，所以组名取 `page`、coverpoint/bin 从 `h` 里组名之后取。
    组名不做命名规范校验：不规范的组名不会被 testplan 命中，会落到“未登记”。
    """
    t = p.get("t")
    if t == "covergroup":
        page = p.get("page")
        group = _strip_anon(page.split("/", 1)[1]) if page.startswith("v_covergroup/") else ""
        parts = p.get("h").split(".")
        if not group:
            group = next((_strip_anon(s) for s in parts
                          if s.startswith(ANON_PREFIX) or s.startswith("cg_")), "")
        if not group:
            return None
        cp = b = ""
        for i, seg in enumerate(parts):
            if _strip_anon(seg) == group:
                cp = parts[i + 1] if i + 1 < len(parts) else ""
                b = parts[i + 2] if i + 2 < len(parts) else ""
                break
        return group, cp, p.get("bin") or b
    if t == "user":
        label = p.get("o") or p.get("h").split(".")[-1]
        if not label:
            return None
        return _strip_anon(label), "", label
    return None


def collect(points: list[Point]) -> dict[tuple[str, str, str], Bin]:
    """同 (group, coverpoint, bin) 的多点（per_instance）合并计数，只留一个代表位置。"""
    out: dict[tuple[str, str, str], Bin] = {}
    for p in points:
        key = functional_key(p)
        if key is None:
            continue
        cur = out.get(key)
        if cur is None:
            out[key] = Bin(*key, count=p.count, file=p.get("f"), line=p.get("l"))
        else:
            cur.count += p.count
    return out


def _pct(hit: int, total: int) -> float:
    return round(100.0 * hit / total, 2) if total else 0.0


def associate(bins: dict[tuple[str, str, str], Bin],
              entries: list[tuple[str, str]]) -> dict:
    rows, gaps, registered = [], [], set()
    for tp, entry in entries:
        group, _, cp = entry.partition(".")
        matched = {k: b for k, b in bins.items()
                   if k[0] == group and (not cp or k[1] == cp)}
        for k in matched:
            registered.add((k[0], k[1]))
        if not matched:
            gaps.append({"tp": tp, "coverage": entry,
                         "reason": "dat 里没有对应点（covergroup 被 COVERIGN 忽略 / 没跑到 / 被 exclude）"})
            continue
        hit = sum(1 for b in matched.values() if b.count > 0)
        uncovered = sorted(f"{k[1]}.{k[2]} @ {b.file}:{b.line}"
                           for k, b in matched.items() if b.count == 0)
        rows.append({"tp": tp, "coverage": entry, "hit": hit, "total": len(matched),
                     "pct": _pct(hit, len(matched)), "uncovered": uncovered})

    unregistered: dict[tuple[str, str], str] = {}
    for (group, cp, _), b in bins.items():
        if (group, cp) not in registered:
            unregistered.setdefault((group, cp), f"{group}.{cp} @ {b.file}:{b.line}")
    return {"functional": rows, "gaps": gaps,
            "unregistered": [unregistered[k] for k in sorted(unregistered)]}


def functional_pct(rows: list[dict]) -> tuple[int, int]:
    hit = sum(r["hit"] for r in rows)
    total = sum(r["total"] for r in rows)
    return hit, total
