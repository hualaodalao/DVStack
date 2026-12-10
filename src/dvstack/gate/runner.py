"""dv gate：读 regress / coverage / formal 的 summary.json + testplan + signoff 配置，给出签核结论。"""
import hashlib
from datetime import date, datetime
from pathlib import Path

from .. import __version__
from ..flow import FlowError
from ..flow.config import resolve_dut
from . import checks, report as report_mod, result as result_mod, settings as settings_mod

SOURCE_GATES = ("regress", "coverage", "formal")


def _rel(root: Path, p: Path | None) -> str | None:
    if p is None:
        return None
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return p.as_posix()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_text().encode()).hexdigest()


def _match(items: list[dict], gate: str, waivers: list[dict], today: str) -> None:
    index = {(w["gate"], w["item"]): w for w in waivers}
    for it in items:
        w = None if it["kind"] in checks.NON_WAIVABLE else index.get((gate, it["item"]))
        it["waiver"] = w["id"] if w else None
        it["waived"] = bool(w) and w["expires"] >= today
        it["waiver_expired"] = bool(w) and w["expires"] < today


def _status(items: list[dict], na: bool = False) -> str:
    if na:
        return "na"
    if any(not it["waived"] for it in items):
        return "fail"
    return "waived" if items else "pass"


def _stale_warning(name: str, source: dict, tp_mtime: float) -> str | None:
    started = source.get("started_at")
    if not started:
        return None
    try:
        t = datetime.fromisoformat(started)
    except ValueError:
        return None
    if t.timestamp() >= tp_mtime:
        return None
    tp_time = datetime.fromtimestamp(tp_mtime).isoformat(timespec="seconds")
    return (f"{name} run {source.get('run_id')} 早于 testplan 最后修改（{tp_time}），"
            f"结论可能已陈旧")


def run_gate(root: Path, project: dict, *, dut: str | None = None, tier: str | None = None,
             regress: str | None = None, formal: str | None = None, coverage: str | None = None,
             list_only: bool = False, out=print) -> dict:
    dut = resolve_dut(project, dut)
    cfg = settings_mod.load_settings(root, dut)
    tier = tier or cfg["tier"]
    if tier not in settings_mod.TIERS:
        raise FlowError(f"tier 必须是 {settings_mod.TIERS} 之一，got {tier!r}")
    tps = checks.testpoints(root, dut)
    tp_path = root / "testplan" / f"{dut}_testplan.yaml"
    tp_sha = _sha(tp_path)

    enabled = cfg["gates"]
    disabled = [g for g in settings_mod.GATES if g not in enabled]
    gates: dict[str, dict] = {}
    if "regress" in enabled:
        gates["regress"] = checks.check_regress(root, dut, tier, tps, regress)
    if "coverage" in enabled:
        gates["coverage"] = checks.check_coverage(root, dut, tps, coverage)
    if "formal" in enabled:
        gates["formal"] = checks.check_formal(root, dut, tps, formal)
    if "review" in enabled:
        gates["review"] = checks.check_review(root, dut, tps)

    today = date.today().isoformat()
    for name, g in gates.items():
        _match(g["items"], name, cfg["waivers"], today)
        g["status"] = _status(g["items"], g.get("na", False))

    if list_only:
        out(f"gate: dut={dut} tier={tier} gates={','.join(enabled)}")
        for name, g in gates.items():
            src = g.get("source") or {}
            out(f"[{name}] source: {src.get('run_id') or src.get('testplan') or '(无)'}")
            for it in g["items"]:
                out(f"  - {it['item']} ({it['kind']}): {it['detail']}")
            if not g["items"]:
                out("  - (无不达标项)")
        out(f"gate: {len(tps)} testpoint(s), {len(cfg['waivers'])} waiver(s)")
        return {"list_only": True, "dut": dut, "tier": tier, "gates": gates}

    used = {it["waiver"] for g in gates.values() for it in g["items"] if it["waiver"]}
    waivers = [{**w, "used": w["id"] in used, "expired": w["expires"] < today}
               for w in cfg["waivers"]]
    warnings: list[str] = []
    for w in waivers:
        if not w["used"]:
            warnings.append(f"waiver {w['id']} 没有对应的不达标项（僵尸 waiver，建议删除）")
        if w["expired"]:
            warnings.append(f"waiver {w['id']} 已于 {w['expires']} 过期"
                            + ("，对应项仍然阻断" if w["used"] else ""))
    tp_mtime = tp_path.stat().st_mtime
    for name in ("coverage", "formal"):
        g = gates.get(name)
        if g and g.get("source"):
            w = _stale_warning(name, g["source"], tp_mtime)
            if w:
                warnings.append(w)

    verdict = "pass" if all(g["status"] in ("pass", "waived", "na") for g in gates.values()) else "fail"

    started = datetime.now()
    h = hashlib.sha256()
    for name in SOURCE_GATES:
        g = gates.get(name)
        src = g.get("source") if g else None
        h.update(f"{name}={src.get('run_id') if src else '-'}\n".encode())
    h.update(f"{tier}|{tp_sha}|".encode())
    h.update((_sha(cfg["path"]) if cfg["path"] else "-").encode())
    h.update(__version__.encode())
    rid, rd = result_mod.alloc_run_dir(root, f"{dut}_gate_{started.strftime('%Y%m%d')}_{h.hexdigest()[:6]}")

    summary = {
        "run_id": rid, "dvstack_version": __version__,
        "started_at": started.isoformat(timespec="seconds"),
        "dut": dut, "tier": tier,
        "settings": _rel(root, cfg["path"]),
        "testplan": {"path": _rel(root, tp_path), "sha256": tp_sha, "testpoints": len(tps)},
        "gates_enabled": enabled, "gates_disabled": disabled,
        "gates": {name: {"status": g["status"], "note": g.get("note", ""),
                         "source": g.get("source"), "items": g["items"]}
                  for name, g in gates.items()},
        "waivers": waivers, "warnings": warnings, "verdict": verdict,
        "run_dir": _rel(root, rd),
    }
    summary_path = result_mod.write_summary(rd, summary)
    result_mod.append_history(root, summary)
    report_path = rd / "report.md"
    report_path.write_text(report_mod.render_report(summary))

    for name, g in gates.items():
        for it in g["items"]:
            if not it["waived"]:
                out(f"  FAIL {name}: {it['item']} — {it['detail']}")
    out(f"gate: {rid}: {verdict.upper()} — "
        + " ".join(f"{n}={g['status']}" for n, g in gates.items()))
    out(f"  waivers {sum(1 for w in waivers if w['used'])} used / {len(waivers)} total, "
        f"warnings {len(warnings)}")
    out(f"  summary: {summary_path}")
    out(f"  report:  {report_path}")
    return summary
