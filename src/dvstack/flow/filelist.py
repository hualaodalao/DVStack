import shlex
from pathlib import Path

from . import FlowError
from .config import PKG_DIR, design_filelist, plusarg_value

UVM_LIB_DIR = PKG_DIR / "hdl" / "uvm_lib"
UVM_LIB_F = UVM_LIB_DIR / "uvm_lib.f"
TEST_KIND_DIRS = ("directed", "random", "c")


def _abs(base: Path, tok: str) -> list[str]:
    if any(c in tok for c in "*?["):
        hits = sorted(str(p.resolve()) for p in base.glob(tok))
        if not hits:
            raise FlowError(f"no file matches {tok} (base {base})")
        return hits
    p = (base / tok).resolve()
    if not p.exists():
        raise FlowError(f"file not found: {tok} (base {base})")
    return [str(p)]


def rewrite_filelist(path: Path, base: Path) -> tuple[list[str], list[str]]:
    """把 filelist 中的相对路径改写为绝对路径。返回 (lines, source_files)。"""
    lines: list[str] = []
    files: list[str] = []
    for raw in path.read_text().splitlines():
        line = raw.split("//")[0].split("#")[0].strip()
        if not line:
            continue
        if line.startswith("+incdir+"):
            lines.append("+incdir+" + _abs(base, line[len("+incdir+"):])[0])
            continue
        if line.startswith(("+define+", "-define")):
            lines.append(line)
            continue
        try:
            tokens = shlex.split(line)
        except ValueError as e:
            raise FlowError(f"{path}: cannot parse line {raw!r}: {e}") from e
        out: list[str] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in ("-v", "-y"):
                i += 1
                if i >= len(tokens):
                    raise FlowError(f"{path}: {tok} without a path")
                resolved = _abs(base, tokens[i])
                out += [tok, resolved[0]]
                if tok == "-v":
                    files += resolved
            elif tok.startswith(("-", "+")):
                out.append(tok)
            else:
                resolved = _abs(base, tok)
                out += resolved
                files += resolved
            i += 1
        lines.append(" ".join(out))
    return lines, files


def define_conflicts(tb_defines: dict, design_defines: dict) -> list[str]:
    errors = []
    for repo, defs in design_defines.items():
        for name, value in defs.items():
            if name in tb_defines and plusarg_value(tb_defines[name]) != value:
                errors.append(
                    f"define {name}: tb config has {plusarg_value(tb_defines[name])!r}, "
                    f"design {repo} has {value!r}"
                )
    return errors


def test_files(root: Path, dut: str) -> list[Path]:
    out: list[Path] = []
    for kind in TEST_KIND_DIRS:
        d = root / "tests" / dut / kind
        if d.is_dir():
            out += sorted(d.rglob("*.sv"))
    return out


def ral_files(root: Path) -> list[Path]:
    """外部工具生成的 UVM 寄存器模型：ral/*.sv，按文件名排序。"""
    d = root / "ral"
    if not d.is_dir():
        return []
    return sorted(p.resolve() for p in d.glob("*.sv"))


def component_filelists(root: Path, lock: dict) -> list[Path]:
    out = []
    for c in lock.get("component", []) or []:
        base = PKG_DIR if c.get("kind") == "vip" else root
        out.append(base / c["path"] / c["filelist"])
    return out


def build_filelist(root: Path, lock: dict, dut: str, tb_cfg: dict, backend) -> tuple[list[str], list[str]]:
    """生成 build/<dut>/<cfg>/files.f 的内容。顺序固定，见 docs/framework_spec.md §7。"""
    lines: list[str] = []
    files: list[str] = []

    def section(title: str) -> None:
        lines.append(f"# {title}")

    section("uvm")
    uvm = backend.uvm_lines(root, lock)
    lines += uvm
    files += [ln for ln in uvm if not ln.startswith("+")]

    section("uvm_lib")
    l, f = rewrite_filelist(UVM_LIB_F, UVM_LIB_DIR)
    lines += l
    files += f

    for fl in component_filelists(root, lock):
        if not fl.is_file():
            raise FlowError(f"component filelist not found: {fl}")
        section(f"component {fl.name}")
        l, f = rewrite_filelist(fl, fl.parent)
        lines += l
        files += f

    for d in lock.get("design", []) or []:
        base = root / d["path"]
        fl = design_filelist(base, d["name"])
        if not fl.is_file():
            raise FlowError(f"design {d['name']}: {fl} not found; run `dv sync`")
        section(f"design {d['name']}")
        l, f = rewrite_filelist(fl, base)
        lines += l
        files += f

    rals = ral_files(root)
    if rals:
        section("ral")
        for p in rals:
            lines.append(str(p))
            files.append(str(p))

    tb_fl = root / "tb" / dut / f"{dut}_tb.f"
    if not tb_fl.is_file():
        raise FlowError(f"{tb_fl} not found; create it from the dv init scaffold (tb/<dut>/<dut>_tb.f)")
    section("tb")
    l, f = rewrite_filelist(tb_fl, tb_fl.parent)
    lines += l
    files += f

    section("tests")
    for p in test_files(root, dut):
        lines.append(str(p.resolve()))
        files.append(str(p.resolve()))

    if tb_cfg["defines"]:
        section("tb config defines")
        lines += [f"+define+{k}={plusarg_value(v)}" for k, v in tb_cfg["defines"].items()]

    return lines, files
