import json
from pathlib import Path


def results_root(root: Path) -> Path:
    return root / "coverage" / "results"


def alloc_run_dir(root: Path, run_id: str) -> tuple[str, Path]:
    base = results_root(root)
    rid, n = run_id, 1
    while (base / rid).exists():
        n += 1
        rid = f"{run_id}_r{n}"
    d = base / rid
    d.mkdir(parents=True)
    return rid, d


def write_summary(run_dir: Path, summary: dict) -> Path:
    path = run_dir / "summary.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return path


def append_history(root: Path, summary: dict) -> Path:
    path = results_root(root) / "history.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rec = {
        "run_id": summary["run_id"],
        "started_at": summary["started_at"],
        "dut": summary["dut"],
        "configs": summary["configs"],
        "scope": summary["scope"],
        "sources": len(summary["sources"]),
        "verdict": summary["verdict"],
        "gaps": len(summary["gaps"]),
        "code": {k: v["pct"] for k, v in summary["code"].items()},
        "functional_pct": summary["functional_pct"],
    }
    with path.open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path
