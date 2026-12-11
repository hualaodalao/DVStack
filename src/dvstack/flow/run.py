import re
import shlex
import subprocess
import time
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


def _is_c_test(root: Path, dut: str, test: str) -> bool:
    """按 case 文件所在目录判定是否为 C 辅助 case，不依赖 SV 侧按名字识别。"""
    for kind in TEST_KIND_DIRS:
        if (root / "tests" / dut / kind / f"{test}.sv").is_file():
            return kind == "c"
    return False


def _c_status(result_file: Path) -> int | None:
    if not result_file.is_file():
        return None
    for line in result_file.read_text(errors="replace").splitlines():
        if line.startswith("c_status:"):
            try:
                return int(line.split(":", 1)[1])
            except ValueError:
                return None
    return None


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


def simulate(root: Path, project: dict, dut: str, config: str, test: str, seed: int,
             binary: Path, backend, rd: Path, wave: bool = False, timeout: int = 600,
             cov: bool = False) -> dict:
    """跑一次已编译的仿真：拼 plusargs、写 sim.log、解析 DV_RESULT。回归与 dv run 共用。"""
    tb_cfg = load_tb_config(root, dut, config)
    rd.mkdir(parents=True, exist_ok=True)
    result_file = rd / "result.yaml"
    log = rd / "sim.log"
    wave_file = backend.wave_file(rd) if wave else None
    args = plusargs(test, config, seed, tb_cfg, result_file, wave_file)
    args += backend.seed_args(seed)
    cov_file = backend.coverage_db(rd) if cov else None
    if cov_file is not None:
        args.append(backend.coverage_plusarg(cov_file))
    cmd = backend.run_cmd(binary, args)

    t0 = time.monotonic()
    timed_out = False
    with log.open("w") as fh:
        try:
            rc = subprocess.run(cmd, cwd=root, stdout=fh, stderr=subprocess.STDOUT,
                                timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            rc, timed_out = -1, True
    seconds = round(time.monotonic() - t0, 3)

    text = log.read_text(errors="replace")
    m = DV_RESULT_RE.search(text)
    if timed_out:
        kind, dv_result, reason = "timeout", (m.group(4) if m else "FAIL"), "timeout"
    elif m is None:
        kind, dv_result, reason = "crash", "FAIL", "no DV_RESULT line in sim.log"
    elif m.group(4) == "PASS" and rc == 0:
        kind, dv_result, reason = "pass", "PASS", ""
    else:
        kind, dv_result, reason = "fail", m.group(4), ""
    # C 辅助 case 必须由 C 侧回报 PASS；跑完没报错不算自检通过
    if kind == "pass" and _is_c_test(root, dut, test) and _c_status(result_file) != 1:
        kind, dv_result, reason = "fail", "FAIL", "c case did not report DV_STATUS_PASS"
    ok = kind == "pass"
    return {"status": "PASS" if ok else "FAIL", "dv_result": dv_result, "kind": kind,
            "rc": rc, "run_dir": rd, "log": log, "result": result_file,
            "wave": wave_file if wave and wave_file.is_file() else None,
            "coverage": cov_file if cov_file is not None and cov_file.is_file() else None,
            "timed_out": timed_out, "reason": reason, "seconds": seconds}


def run(root: Path, project: dict, dut: str, config: str, test: str, seed: int,
        wave: bool = False, timeout: int = 600, strict: bool = False,
        cov: bool = False) -> dict:
    find_test(root, dut, test)
    backend = get_backend(project["project"]["sim"], load_toolchain())
    binary = build(root, project, dut, config, strict, cov)
    res = simulate(root, project, dut, config, test, seed, binary, backend,
                   run_dir(root, dut, config, test, seed), wave, timeout, cov)
    print(f"run: {test} cfg={config} seed={seed} -> {res['status']}"
          f" (dv_result={res['dv_result']}, rc={res['rc']}{', timeout' if res['timed_out'] else ''})")
    print(f"  log: {res['log']}")
    if res["wave"] is not None:
        print(f"  wave: {res['wave']}")
    if res["coverage"] is not None:
        print(f"  coverage: {res['coverage']}")
    return res


def open_wave(project: dict, wave: Path) -> None:
    # viewer 以 wave 所在目录为 cwd 启动，相对路径会失效
    wave = wave.resolve()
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
