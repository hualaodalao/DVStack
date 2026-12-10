import re
import subprocess
import time
from pathlib import Path

from ..flow import FlowError
from ..flow.config import plusarg_value
from .elab import HARNESS_TOP, read_opts

DONE_RE = re.compile(r"DONE \((\w+), rc=(-?\d+)\)")
TRACE_RE = re.compile(r"(?:counterexample trace|cover trace): (\S+)")
FAILED_RE = re.compile(r"failed assertion (\S+) at (\S+) steps? ([\d, ]+)")
REACHED_RE = re.compile(r"reached cover statement (\S+) at (\S+) steps? ([\d, ]+)")
UNREACHED_RE = re.compile(r"^.*Unreached cover statement at (\S+): (\S+?)(?: \((\S+)\))?\s*$", re.M)
UNREACHED_BLOCK_RE = re.compile(r"^unreached cover statements:\s*$", re.M)
UNREACHED_ITEM_RE = re.compile(r"^\s+(\S+) at (\S+)\s*$")
ERROR_RE = re.compile(r"^.*\bERROR: (.*)$", re.M)
EMPTY_CHECK_RE = re.compile(r"selection is empty: t:\$check")


def _steps(raw: str) -> int:
    return int(raw.split(",")[0].strip())


def _unreached(text: str) -> list[dict]:
    out: list[dict] = []
    for path, cell, alt in UNREACHED_RE.findall(text):
        out.append({"src": path, "label": alt or cell})
    m = UNREACHED_BLOCK_RE.search(text)
    if m:
        for line in text[m.end():].splitlines():
            if not line.strip():
                continue
            item = UNREACHED_ITEM_RE.match(line)
            if not item:
                break
            out.append({"src": item.group(2), "label": item.group(1)})
    seen, uniq = set(), []
    for rec in out:
        key = (rec["label"], rec["src"])
        if key not in seen:
            seen.add(key)
            uniq.append(rec)
    return uniq


def engine_lines(mode: str, engine: str) -> tuple[list[str], list[str]]:
    """返回 ([engines] 行, 额外 [options] 行)。"""
    if engine == "pdr":
        if mode != "prove":
            raise FlowError("engine pdr 只用于 mode prove")
        return ["abc pdr"], ["aigsmt z3"]
    if mode == "prove":
        return ["smtbmc z3", "smtbmc --induction z3"], []
    return ["smtbmc z3"], []


def script_lines(top: str, src: dict, defines: dict, params: dict,
                 prop_files: list[Path], harness: Path) -> list[str]:
    lines = ["read_verilog -formal -sv" + read_opts(defines, src["incdirs"])
             + " " + " ".join(src["files"])]
    for name, value in params.items():
        lines.append(f"chparam -set {name} {plusarg_value(value)} {top}")
    lines += [f"hierarchy -top {top}", "proc", f"expose {top}"]
    lines.append("read_verilog -formal -sv "
                 + " ".join(str(p) for p in prop_files) + " " + str(harness))
    lines += [f"prep -top {HARNESS_TOP}", "select -assert-any t:$check"]
    return lines


def sby_text(*, mode: str, depth: int, timeout: int, multiclock: bool, engine: str,
             script: list[str]) -> str:
    engines, extra = engine_lines(mode, engine)
    opts = [f"mode {mode}", f"depth {depth}", f"timeout {timeout}"]
    if multiclock:
        opts.append("multiclock on")
    opts += extra
    return "\n".join(["[options]", *opts, "", "[engines]", *engines, "",
                      "[script]", *script, ""]) + "\n"


def run(sby_file: Path, workdir: Path, timeout: int) -> dict:
    workdir.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["sby", "-f", "-d", str(workdir), str(sby_file)]
    start = time.monotonic()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout + 60, cwd=workdir.parent)
        rc, timed_out = r.returncode, False
    except subprocess.TimeoutExpired:
        rc, timed_out = None, True
    log = workdir / "logfile.txt"
    text = log.read_text(errors="replace") if log.is_file() else ""
    return {"rc": rc, "timed_out": timed_out, "seconds": round(time.monotonic() - start, 3),
            "log": log, "text": text}


def _traces(text: str, workdir: Path) -> list[Path]:
    out: list[Path] = []
    for name in TRACE_RE.findall(text):
        p = Path(name)
        if not p.is_absolute():
            p = workdir.parent / name
        if p.is_file() and p not in out:
            out.append(p)
    if not out:
        out = sorted(workdir.glob("engine_*/trace*.vcd"))
    return out


def parse(res: dict, mode: str, workdir: Path) -> dict:
    text = res["text"]
    done = list(DONE_RE.finditer(text))
    raw = done[-1].group(1) if done else None
    if raw is None:
        status = "timeout" if res["timed_out"] else "error"
    elif raw == "PASS":
        status = {"prove": "proved", "bmc": "bounded_pass", "cover": "cover_reached"}[mode]
    elif raw == "FAIL":
        status = "cover_unreached" if (mode == "cover" and UNREACHED_RE.search(text)) else "cex"
    elif raw == "UNKNOWN":
        status = "unknown"
    elif raw == "TIMEOUT":
        status = "timeout"
    else:
        status = "error"

    reason = ""
    if status == "error":
        if EMPTY_CHECK_RE.search(text):
            reason = "零断言守卫触发：elaborate 后没有任何断言单元（property 里没有 assert）"
        else:
            m = ERROR_RE.search(text)
            reason = m.group(1).strip() if m else "sby 未给出 DONE 行"
    elif status == "timeout":
        reason = "超过 timeout"
    elif status == "unknown":
        reason = "引擎未给出结论（k-induction 未闭合或引擎能力不足）"

    return {
        "status": status, "sby_status": raw, "rc": res["rc"], "seconds": res["seconds"],
        "reason": reason,
        "traces": [str(p) for p in _traces(text, workdir)],
        "failed": [{"label": a, "src": b, "step": _steps(c)} for a, b, c in FAILED_RE.findall(text)],
        "reached": [{"label": a, "src": b, "step": _steps(c)} for a, b, c in REACHED_RE.findall(text)],
        "unreached": _unreached(text),
    }
