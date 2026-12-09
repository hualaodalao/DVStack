import json
from pathlib import Path
from xml.etree import ElementTree as ET

from ..flow import FlowError


def results_root(root: Path) -> Path:
    return root / "regress" / "results"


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
        "testlist": summary["testlist"]["path"],
        "tier": summary["testlist"]["tier"],
        "jobs": summary["counts"]["jobs"],
        "ok": summary["counts"]["ok"],
        "bad": summary["counts"]["bad"],
        "bad_tests": sorted({r["test"] for r in summary["results"] if r["verdict"] == "bad"}),
    }
    with path.open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def load_summary(root: Path, run_id: str) -> dict:
    path = results_root(root) / run_id / "summary.json"
    if not path.is_file():
        raise FlowError(f"no summary.json for run {run_id!r}: {path}")
    return json.loads(path.read_text())


def write_junit(path: Path, summary: dict) -> Path:
    c = summary["counts"]
    suite = ET.Element("testsuite", name=summary["run_id"], tests=str(c["jobs"]),
                       failures=str(c["bad"]), time=str(summary["duration_s"]))
    for r in summary["results"]:
        name = f"{r['test']}@{r['config']}#s{r['seed']}"
        if r.get("iterations", 1) > 1:
            name += f"_i{r['iteration']}"
        tc = ET.SubElement(suite, "testcase", name=name, classname=r["dut"],
                           time=str(r["seconds"]))
        if r["verdict"] == "bad":
            msg = ": ".join(x for x in (r.get("error_id"), r.get("error_msg")) if x) or r["kind"]
            f = ET.SubElement(tc, "failure", message=msg, type=r["kind"])
            f.text = f"log: {r['log']}"
        elif r.get("expect") == "fail":
            so = ET.SubElement(tc, "system-out")
            so.text = f"expected fail, observed {r['kind']}"
    path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(suite).write(path, encoding="utf-8", xml_declaration=True)
    return path
