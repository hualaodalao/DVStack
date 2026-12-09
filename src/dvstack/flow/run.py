import re
import shlex
import subprocess
from pathlib import Path

from . import FlowError
from .backends import get_backend
from .build import build
from .config import load_tb_config, plusarg_value
from .toolchain import load_toolchain, tool_output

DV_RESULT_RE = re.compile(
    r"DV_RESULT:\s*TEST=(\S+)\s+CONFIG=(\S+)\s+SEED=(\d+)\s+STATUS=(PASS|FAIL)"
)
TEST_KIND_DIRS = ("directed", "random", "c")


def run_dir(root: Path, dut: str, config: str, test: str, seed: int) -> Path:
    return root / "regress" / "results" / "runs" / dut / config / f"{test}_s{seed}"


def find_test(root: Path, dut: str, test: str) -> Path:
    for kind in TEST_KIND_DIRS:
        p = root / "tests" / dut / kind / f"{test}.sv"
        if p.is_file():
            return p
    found = sorted(p.stem for kind in TEST_KIND_DIRS
                   for p in (root / "tests" / dut / kind).glob("*.sv"))
    raise FlowError(f"test {test} not found under tests/{dut}/{{{','.join(TEST_KIND_DIRS)}}}; "
                    f"available: {found}")


def plusargs(test: str, config: str, seed: int, tb_cfg: dict, result_file: Path,
             wave: Path | None) -> list[str]:
    args = [
        f"+UVM_TESTNAME={test}", f"+UVM_SEED={seed}",
        f"+DV_TEST={test}", f"+DV_CFG={config}", f"+DV_SEED={seed}",
    ]
    for k, v in tb_cfg["plusargs"].items():
        args.append(f"+DV_PA_{k}={plusarg_value(v)}")
    for key, name in (("clk_ns", "DV_CLK_NS"), ("rst_ns", "DV_RST_NS")):
        if tb_cfg.get(key) is not None:
            args.append(f"+{name}={plusarg_value(tb_cfg[key])}")
    args.append(f"+DV_RESULT_FILE={result_file}")
    if wave is not None:
        args.append(f"+DV_WAVE={wave}")
    return args


def run(root: Path, project: dict, dut: str, config: str, test: str, seed: int,
        wave: bool = False, timeout: int = 600, strict: bool = False) -> dict:
    find_test(root, dut, test)
    backend = get_backend(project["project"]["sim"], load_toolchain())
    binary = build(root, project, dut, config, strict)
    tb_cfg = load_tb_config(root, dut, config)

    rd = run_dir(root, dut, config, test, seed)
    rd.mkdir(parents=True, exist_ok=True)
    result_file = rd / "result.yaml"
    log = rd / "sim.log"
    wave_path = backend.wave_file(rd) if wave else None
    cmd = backend.run_cmd(binary, plusargs(test, config, seed, tb_cfg, result_file, wave_path))

    timed_out = False
    with log.open("w") as fh:
        try:
            rc = subprocess.run(cmd, cwd=root, stdout=fh, stderr=subprocess.STDOUT,
                                timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            rc, timed_out = -1, True

    text = log.read_text(errors="replace")
    m = DV_RESULT_RE.search(text)
    if m is None:
        status, reason = "FAIL", ("timeout" if timed_out else "no DV_RESULT line in sim.log")
    else:
        status, reason = m.group(4), ""
    ok = (status == "PASS" and rc == 0 and not timed_out)
    print(f"run: {test} cfg={config} seed={seed} -> {'PASS' if ok else 'FAIL'}"
          f" (dv_result={status}, rc={rc}{', timeout' if timed_out else ''})")
    print(f"  log: {log}")
    if wave_path is not None and wave_path.is_file():
        print(f"  wave: {wave_path}")
    return {"status": "PASS" if ok else "FAIL", "rc": rc, "run_dir": rd, "log": log,
            "result": result_file, "wave": wave_path if wave and wave_path.is_file() else None,
            "timed_out": timed_out, "reason": reason}


def open_wave(project: dict, wave: Path) -> None:
    if not wave.is_file():
        raise FlowError(f"waveform not found: {wave}; run with --wave first")
    toolchain = load_toolchain()
    backend = get_backend(project["project"]["sim"], toolchain)
    wf = toolchain.get("waveform", {}) or {}
    order = [backend.wave_tool] + [n for n in wf if n != backend.wave_tool]
    for name in order:
        entry = wf.get(name) or {}
        check, tpl = entry.get("check"), entry.get("open")
        if not check or not tpl or tool_output(check) is None:
            continue
        cmd = shlex.split(tpl.format(wave=str(wave)))
        print("wave: " + " ".join(cmd))
        subprocess.Popen(cmd, cwd=wave.parent)
        return
    raise FlowError(f"no waveform viewer available; toolchain.yaml waveform has {sorted(wf)}")


def wave_path(root: Path, project: dict, dut: str, config: str, test: str, seed: int) -> Path:
    backend = get_backend(project["project"]["sim"], load_toolchain())
    return backend.wave_file(run_dir(root, dut, config, test, seed))
