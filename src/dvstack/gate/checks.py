"""四项门禁的判定细则：只读已有 summary.json 与 testplan，不重跑任何工具。"""
import hashlib
import json
from pathlib import Path

import yaml

from ..coverage import result as coverage_result
from ..flow import FlowError
from ..formal import result as formal_result
from ..regress import result as regress_result
from ..testplan import CASE_RE, STATUSES

REVIEW_FLOOR = "reviewed"
# 数据源缺失与 testlist 陈旧不能靠 waiver 绕过：没有可核对的产物就无从签核。
NON_WAIVABLE = ("source", "stale")
MAX_DETAIL_BINS = 5


def _norm(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _item(item: str, kind: str, detail: str) -> dict:
    return {"item": item, "kind": kind, "detail": detail}


def _read_json(path: Path):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _latest(base: Path, keep) -> dict | None:
    best = None
    for path in sorted(base.glob("*/summary.json")):
        data = _read_json(path)
        if not data or not keep(data):
            continue
        key = (str(data.get("started_at", "")), str(data.get("run_id", "")))
        if best is None or key > best[0]:
            best = (key, data)
    return best[1] if best else None


def load_run(base: Path, run_id: str, what: str) -> dict:
    data = _read_json(base / run_id / "summary.json")
    if data is None:
        raise FlowError(f"{what} run {run_id!r} 没有可读的 summary.json（{base / run_id}）")
    return data


def testpoints(root: Path, dut: str) -> list[dict]:
    path = root / "testplan" / f"{dut}_testplan.yaml"
    if not path.is_file():
        raise FlowError(f"{path.relative_to(root).as_posix()} not found; "
                        f"testplan 是门禁判定的唯一真源")
    plan = yaml.safe_load(path.read_text()) or {}
    out: list[dict] = []
    for feat in plan.get("features", []) or []:
        for tp in feat.get("testpoints", []) or []:
            cov = tp.get("coverage")
            out.append({
                "id": tp.get("id", ""),
                "priority": tp.get("priority", ""),
                "method": _norm(tp.get("method")),
                "status": tp.get("status", ""),
                "cases": _norm(tp.get("cases")),
                "coverage": [str(e) for e in (cov if isinstance(cov, list) else ([cov] if cov else []))],
            })
    return out


def check_regress(root: Path, dut: str, tier: str, tps: list[dict],
                  run_id: str | None = None) -> dict:
    base = regress_result.results_root(root)
    if run_id:
        s = load_run(base, run_id, "regress")
        tl = s.get("testlist") or {}
        if tl.get("dut") != dut or tl.get("tier") != tier:
            raise FlowError(f"regress run {run_id!r} 是 dut={tl.get('dut')} tier={tl.get('tier')}，"
                            f"不是 dut={dut} tier={tier}")
    else:
        s = _latest(base, lambda d: (d.get("testlist") or {}).get("dut") == dut
                    and (d.get("testlist") or {}).get("tier") == tier)
    if s is None:
        return {"source": None, "items": [_item(
            f"regress:{tier}", "source",
            f"没有 dut={dut} tier={tier} 的 regress run；"
            f"先跑 `dv regress -l regress/testlists/{dut}_{tier}.yaml`")]}
    tl = s.get("testlist") or {}
    rel = tl.get("path") or ""
    source = {"run_id": s["run_id"], "run_dir": s.get("run_dir"),
              "started_at": s.get("started_at"), "testlist": rel,
              "testlist_sha256": tl.get("sha256"), "stale": False}
    items: list[dict] = []
    path = root / rel if rel else None
    if path is None or not path.is_file():
        source["stale"] = True
        items.append(_item(f"regress:{rel or '?'}", "stale",
                           "run 记录的 testlist 文件已不存在，无法确认结果对应当前 testlist"))
    else:
        cur = hashlib.sha256(path.read_text().encode()).hexdigest()
        if cur != tl.get("sha256"):
            source["stale"] = True
            source["current_sha256"] = cur
            items.append(_item(
                f"regress:{rel}", "stale",
                f"testlist 已改动（run {str(tl.get('sha256'))[:12]} ≠ 当前 {cur[:12]}），"
                f"这次回归不是当前 testlist 跑的"))

    jobs: dict[str, list[dict]] = {}
    for r in s.get("results", []):
        jobs.setdefault(r.get("tp") or r.get("test", ""), []).append(r)
    for tid in sorted(jobs):
        rs = jobs[tid]
        bad = [r for r in rs if r.get("verdict") != "ok"]
        if not bad:
            continue
        detail = "; ".join(f"{r.get('test')}@{r.get('config')}#s{r.get('seed')} "
                           f"kind={r.get('kind')} expect={r.get('expect')}" for r in bad)
        items.append(_item(tid, "bad_job", f"{len(bad)}/{len(rs)} 个 job 不达标：{detail}"))
    for tp in tps:
        if tp["priority"] not in ("P0", "P1"):
            continue
        # 只含 formal 的 testpoint 由 formal 门禁核对，回归里本来就没有它的 job。
        if not any(m in ("dir", "rand", "c") for m in tp["method"]):
            continue
        rs = jobs.get(tp["id"], [])
        if not rs:
            items.append(_item(tp["id"], "tp_uncovered",
                               f"{tp['priority']} testpoint 在这次回归里没有任何 job"))
        elif not any(r.get("verdict") == "ok" for r in rs):
            items.append(_item(tp["id"], "tp_uncovered",
                               f"{tp['priority']} testpoint 没有 verdict=ok 的 job"))
    return {"source": source, "items": items}


def check_coverage(root: Path, dut: str, tps: list[dict], run_id: str | None = None) -> dict:
    base = coverage_result.results_root(root)
    s = load_run(base, run_id, "coverage") if run_id else _latest(base, lambda d: d.get("dut") == dut)
    if s is None:
        return {"source": None, "items": [_item(
            "coverage", "source",
            "没有 coverage run；先跑 `dv regress --cov` 再 `dv coverage`")]}
    source = {"run_id": s["run_id"], "run_dir": s.get("run_dir"),
              "started_at": s.get("started_at"), "configs": s.get("configs"),
              "verdict": s.get("verdict")}
    items: list[dict] = []
    for t, v in sorted((s.get("code") or {}).items()):
        if not v.get("ok"):
            items.append(_item(f"code:{t}", "code", f"{v.get('pct')}% < 阈值 {v.get('threshold')}%"))
    if not s.get("functional_ok", True):
        items.append(_item("functional", "functional",
                           f"{s.get('functional_hit')}/{s.get('functional_total')} = "
                           f"{s.get('functional_pct')}% < 阈值 {s.get('functional_threshold')}%"))
    gaps = {g.get("coverage") for g in s.get("gaps", [])}
    for g in s.get("gaps", []):
        items.append(_item(f"gap:{g.get('coverage')}", "gap",
                           f"{g.get('tp')}: {g.get('reason')}"))
    rows = {(r.get("tp"), r.get("coverage")): r for r in s.get("functional", [])}
    for tp in tps:
        if tp["priority"] not in ("P0", "P1"):
            continue
        for entry in tp["coverage"]:
            if entry in gaps:
                continue
            row = rows.get((tp["id"], entry))
            if row is None:
                items.append(_item(entry, "cov_item", f"{tp['id']}: coverage 报告里没有该条目"))
            elif row.get("hit") != row.get("total"):
                miss = ", ".join((row.get("uncovered") or [])[:MAX_DETAIL_BINS])
                items.append(_item(entry, "cov_item",
                                   f"{tp['id']}: {row.get('hit')}/{row.get('total')} bins 命中"
                                   + (f"，未命中 {miss}" if miss else "")))
    return {"source": source, "items": items}


def check_formal(root: Path, dut: str, tps: list[dict], run_id: str | None = None) -> dict:
    formal_tps = [tp for tp in tps if "formal" in tp["method"]]
    if not formal_tps:
        return {"source": None, "items": [], "na": True,
                "note": "testplan 里没有 method: formal 的 testpoint"}
    base = formal_result.results_root(root)
    s = load_run(base, run_id, "formal") if run_id else _latest(base, lambda d: d.get("dut") == dut)
    if s is None:
        return {"source": None, "items": [_item(
            "formal", "source", "没有 formal run；先跑 `dv formal --config <cfg>`")]}
    source = {"run_id": s["run_id"], "run_dir": s.get("run_dir"),
              "started_at": s.get("started_at"), "config": s.get("config")}
    results = {r.get("case"): r for r in s.get("results", [])}
    items: list[dict] = []
    for tp in formal_tps:
        for case in tp["cases"]:
            m = CASE_RE.match(case)
            if not m or m["kind"] != "formal":
                continue
            r = results.get(case)
            if r is None:
                items.append(_item(case, "formal_missing", f"{tp['id']}: 该 case 不在这次 formal run 里"))
            elif r.get("verdict") != "ok":
                reason = f"；{r['reason']}" if r.get("reason") else ""
                items.append(_item(case, "formal_case",
                                   f"status={r.get('status')} expect={r.get('expect')}{reason}"))
            elif r.get("status") in ("bounded_pass", "unknown") and not r.get("expect_explicit"):
                items.append(_item(
                    case, "formal_undeclared",
                    f"status={r.get('status')}（depth={r.get('depth')}）不是显式声明的 expect；"
                    f"在 formal/{dut}.yaml 的 cases.{case} 写 expect，"
                    f"或加 waiver 注明 depth 与理由"))
    return {"source": source, "items": items}


def check_review(root: Path, dut: str, tps: list[dict]) -> dict:
    floor = STATUSES.index(REVIEW_FLOOR)
    items: list[dict] = []
    for tp in tps:
        st = tp["status"]
        if st not in STATUSES:
            items.append(_item(tp["id"], "review_status", f"status {st!r} 不在 {STATUSES} 里"))
        elif STATUSES.index(st) < floor:
            items.append(_item(tp["id"], "review_status",
                               f"status={st}，签核要求至少 {REVIEW_FLOOR}"))
    return {"source": {"testplan": f"testplan/{dut}_testplan.yaml", "testpoints": len(tps)},
            "items": items}
