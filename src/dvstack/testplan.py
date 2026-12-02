import re
import tomllib
from pathlib import Path

import yaml

TP_RE = re.compile(r"^TP-(?P<dut>[a-z][a-z0-9_]*)-(?P<nn>\d{2})\.(?P<mm>\d{2})$")
CASE_RE = re.compile(
    r"^(?P<dut>[a-z][a-z0-9_]*)_tp(?P<nn>\d{2})_(?P<mm>\d{2})_(?P<kind>dir|rand|c|formal)_(?P<idx>\d{2})$"
)
CG_RE = re.compile(r"^cg_(?P<dut>[a-z][a-z0-9_]*)_tp(?P<nn>\d{2})_(?P<mm>\d{2})(\.\w+)?$")
KIND_DIR = {"dir": "directed", "rand": "random", "c": "c", "formal": "formal"}
PRIORITIES = ("P0", "P1", "P2")
METHODS = ("dir", "rand", "c", "formal")
STATUSES = ("draft", "reviewed", "passing", "covered", "signed")


def load_repo(root: Path) -> dict:
    with (root / "dv.toml").open("rb") as fh:
        duts = tomllib.load(fh)["project"]["duts"]
    configs = {
        d: sorted(p.stem for p in (root / "tb" / d / "configs").glob("*.yaml")) for d in duts
    }
    return {"duts": duts, "configs": configs}


def _iter_testpoints(plan: dict):
    for feat in plan.get("features", []):
        for tp in feat.get("testpoints", []):
            yield feat, tp


def _normalize(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def check_testplan(root: Path, plan_path: Path, repo: dict | None = None) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    repo = repo or load_repo(root)
    plan = yaml.safe_load(plan_path.read_text())
    dut = plan.get("dut")
    if dut not in repo["duts"]:
        errors.append(f"dut '{dut}' not in dv.toml project.duts {repo['duts']}")
        return errors, warnings

    registered = set()
    seen_tp, seen_feat = set(), set()
    for feat in plan.get("features", []):
        fid = feat.get("id")
        if fid in seen_feat:
            errors.append(f"duplicate feature id {fid}")
        seen_feat.add(fid)
        for tp in feat.get("testpoints", []):
            tid = tp.get("id", "")
            m = TP_RE.match(tid)
            if not m:
                errors.append(f"bad testpoint id '{tid}' (expect TP-<dut>-<nn>.<mm>)")
                continue
            if tid in seen_tp:
                errors.append(f"duplicate testpoint id {tid}")
            seen_tp.add(tid)
            if m["dut"] != dut:
                errors.append(f"{tid}: dut part '{m['dut']}' != plan dut '{dut}'")
            if tp.get("priority") not in PRIORITIES:
                errors.append(f"{tid}: priority '{tp.get('priority')}' not in {PRIORITIES}")
            methods = _normalize(tp.get("method"))
            if not methods or any(x not in METHODS for x in methods):
                errors.append(f"{tid}: method {methods} must be subset of {METHODS}")
            if tp.get("status") not in STATUSES:
                errors.append(f"{tid}: status '{tp.get('status')}' not in {STATUSES}")

            cases = _normalize(tp.get("cases"))
            if not cases and "formal" not in methods:
                warnings.append(f"{tid}: no case registered")
            for c in cases:
                cm = CASE_RE.match(c)
                if not cm:
                    errors.append(f"{tid}: bad case name '{c}' (expect <dut>_tp<nn>_<mm>_<kind>_<idx>)")
                    continue
                if (cm["nn"], cm["mm"], cm["dut"]) != (m["nn"], m["mm"], dut):
                    errors.append(f"{tid}: case '{c}' does not belong to this testpoint")
                if cm["kind"] not in methods:
                    errors.append(f"{tid}: case '{c}' kind '{cm['kind']}' not in method {methods}")
                path = root / "tests" / dut / KIND_DIR[cm["kind"]] / f"{c}.sv"
                if not path.is_file():
                    errors.append(f"{tid}: case file missing {path.relative_to(root)}")
                registered.add(c)

            for cov in _normalize(tp.get("coverage")):
                g = CG_RE.match(cov)
                if not g or (g["nn"], g["mm"], g["dut"]) != (m["nn"], m["mm"], dut):
                    errors.append(f"{tid}: coverage '{cov}' must be cg_{dut}_tp{m['nn']}_{m['mm']}[.<coverpoint>]")

            cfgs = tp.get("configs", "all")
            if cfgs != "all":
                for cfg in _normalize(cfgs):
                    if cfg not in repo["configs"][dut]:
                        errors.append(f"{tid}: config '{cfg}' not in tb/{dut}/configs/")

    for path in sorted((root / "tests" / dut).rglob("*.sv")):
        if not CASE_RE.match(path.stem):
            errors.append(f"unrecognized test file {path.relative_to(root)} (name must be <dut>_tp<nn>_<mm>_<kind>_<idx>)")
        elif path.stem not in registered:
            errors.append(f"orphan case {path.relative_to(root)} not registered in {plan_path.name}")

    for tl in sorted((root / "regress" / "testlists").glob(f"{dut}_*.yaml")):
        for entry in yaml.safe_load(tl.read_text()).get("tests", []) or []:
            t = entry.get("test")
            if t not in registered:
                errors.append(f"{tl.name}: test '{t}' not registered in {plan_path.name}")
            if entry.get("tp") and entry["tp"] not in seen_tp:
                errors.append(f"{tl.name}: tp '{entry['tp']}' not in {plan_path.name}")
    return errors, warnings


def render_markdown(plan: dict) -> str:
    tps = [tp for _, tp in _iter_testpoints(plan)]
    lines = [f"# Testplan — {plan['dut']} (v{plan.get('version', '?')})", ""]

    def dist(key, values):
        return " / ".join(f"{v} {sum(1 for t in tps if t.get(key) == v)}" for v in values)

    def dist_method():
        return " / ".join(f"{v} {sum(1 for t in tps if v in _normalize(t.get('method')))}" for v in METHODS)

    lines += [
        f"testpoint 总数 {len(tps)}",
        "",
        "| 维度 | 分布 |",
        "|---|---|",
        f"| priority | {dist('priority', PRIORITIES)} |",
        f"| method | {dist_method()} |",
        f"| status | {dist('status', STATUSES)} |",
        "",
    ]
    for feat in plan.get("features", []):
        lines += [f"## {feat['id']} {feat.get('name', '')}", "", feat.get("desc", ""), "",
                  "| ID | 描述 | P | method | cases | configs | coverage | status |",
                  "|---|---|---|---|---|---|---|---|"]
        for tp in feat.get("testpoints", []):
            lines.append(
                f"| {tp['id']} | {tp.get('desc', '')} | {tp.get('priority', '')} | {','.join(_normalize(tp.get('method')))} | "
                f"{'<br>'.join(_normalize(tp.get('cases')))} | {tp.get('configs', 'all')} | "
                f"{'<br>'.join(_normalize(tp.get('coverage')))} | {tp.get('status', '')} |"
            )
        lines.append("")
    return "\n".join(lines)
