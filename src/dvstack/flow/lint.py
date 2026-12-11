import re
import shlex
import tomllib
from pathlib import Path

from ..testplan import CASE_RE
from .config import LOCK_NAME, PKG_DIR, design_filelist
from .csrc import SHARED_DIR_NAME

PHASES = ("build", "connect", "end_of_elaboration", "start_of_simulation", "run",
          "extract", "check", "report", "final")
PHASE_DECL_RE = re.compile(
    r"\b(?:function|task)\s+(?:void\s+|bit\s+|int\s+)?(" + "|".join(PHASES) + r")_phase\s*\("
)
CLASS_RE = re.compile(r"^\s*class\s+(\w+)\s+extends\s+([\w#\s(),]+?)\s*;", re.M)
CFGDB_RE = re.compile(r"uvm_config_db\s*#\s*\([^)]*\)\s*::\s*(?:set|get)\s*\((.*?)\)\s*;", re.S)
QUOTED_STAR_RE = re.compile(r'"[^"]*\*[^"]*"')
COMMENT_RE = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
ALLOWED_FILELIST_OPTS = ("+define+", "-define", "+incdir+", "-v", "-y")
FRAMEWORK_PKGS = ("uvm", "dvstack")
TEST_KIND_DIRS = ("directed", "random", "c")
SIM_HEADERS = ("svdpi.h", "vpi.h", "uvm_dpi.svh")
C_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]+)[>"]', re.M)
C_MAIN_RE = re.compile(r"(?m)^\s*(?:int|void)\s+main\s*\(")
C_DEF_RE = re.compile(r"(?m)^[A-Za-z_][\w \t\*]*?\b([A-Za-z_]\w*)\s*\([^;{]*\)\s*\{")
C_KEYWORDS = {"if", "while", "for", "switch", "return", "sizeof", "else", "do"}
DPI_IMPORT_RE = re.compile(r'import\s+"DPI-C"\s+[^;]*?(\w+)\s*\(')


def strip_comments(text: str) -> str:
    return COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def user_files(root: Path, dut: str) -> list[Path]:
    return sorted((root / "tb" / dut).rglob("*.sv")) + sorted((root / "tests" / dut).rglob("*.sv"))


def lock_components(root: Path) -> list[dict]:
    """dv.lock 里登记的组件；没跑过 dv sync 时返回空表，lint 不因此失败。"""
    path = root / LOCK_NAME
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        return tomllib.load(fh).get("component", []) or []


def component_dir(root: Path, comp: dict) -> Path:
    base = PKG_DIR if comp.get("kind") == "vip" else root
    return base / comp.get("path", "")


def component_pkgs(root: Path) -> set[str]:
    """已加载组件提供的 package 名（<x>_pkg.sv 的词干）。"""
    pkgs: set[str] = set()
    for c in lock_components(root):
        d = component_dir(root, c)
        if d.is_dir():
            pkgs |= {p.stem for p in d.glob("*_pkg.sv")}
    return pkgs


def _is_formal(root: Path, path: Path) -> bool:
    parts = path.relative_to(root).parts
    return len(parts) >= 3 and parts[0] == "tests" and parts[2] == "formal"


def _under(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
    except ValueError:
        return False
    return True


def _rel(root: Path, p: Path) -> str:
    return p.relative_to(root).as_posix()


def _extends_base_test(name: str, bases: dict[str, str]) -> bool:
    """允许 test 继承另一个 test（变体 case），只要继承链最终落到 dvstack_base_test。"""
    seen: set[str] = set()
    cur = bases.get(name, "")
    while cur:
        cur = cur.split("#")[0].strip()
        if cur == "dvstack_base_test":
            return True
        if cur in seen:
            return False
        seen.add(cur)
        cur = bases.get(cur, "")
    return False


def lint_structure(root: Path, dut: str, duts: list[str]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    files = user_files(root, dut)
    ral_pkgs = {p.stem for p in (root / "ral").glob("*.sv")}
    comp_pkgs = component_pkgs(root)
    bases: dict[str, str] = {}
    for path in files:
        for name, base in CLASS_RE.findall(strip_comments(path.read_text())):
            bases[name] = base
    for path in files:
        rel = _rel(root, path)
        code = strip_comments(path.read_text())
        classes = CLASS_RE.findall(code)
        parts = path.relative_to(root).parts
        formal = _is_formal(root, path)
        is_testcase = (len(parts) >= 4 and parts[0] == "tests" and parts[2] in TEST_KIND_DIRS)
        if is_testcase:
            if len(classes) != 1:
                errors.append(f"{rel}: expected exactly one class, found {len(classes)}")
            else:
                name, base = classes[0]
                if name != path.stem:
                    errors.append(f"{rel}: class {name} does not match file name")
                if not _extends_base_test(name, bases):
                    errors.append(f"{rel}: test must extend dvstack_base_test "
                                  f"(directly or via another test), found {base.strip()}")
        if not formal:
            for m in PHASE_DECL_RE.finditer(code):
                line = code[: m.start()].count("\n") + 1
                errors.append(f"{rel}:{line}: overriding {m.group(1)}_phase is not allowed; use hooks")
            for m in re.finditer(r"\brun_test\s*\(", code):
                if not (path.parent.name == "top" and path.stem == f"{dut}_top"):
                    line = code[: m.start()].count("\n") + 1
                    errors.append(f"{rel}:{line}: run_test() is only allowed in tb/{dut}/top/{dut}_top.sv")
        for pat, what in ((r"\$finish\b", "$finish"), (r"\$fatal\b", "$fatal"),
                          (r"\$value\$plusargs\b", "$value$plusargs"),
                          (r"\$test\$plusargs\b", "$test$plusargs")):
            for m in re.finditer(pat, code):
                line = code[: m.start()].count("\n") + 1
                errors.append(f"{rel}:{line}: {what} is not allowed in user code")
        for m in CFGDB_RE.finditer(code):
            if QUOTED_STAR_RE.search(m.group(1)):
                line = code[: m.start()].count("\n") + 1
                errors.append(f"{rel}:{line}: config_db scope must be exact (no wildcard)")
        for m in re.finditer(r"\bimport\s+(\w+)_pkg::\*", code):
            if (m.group(1) not in duts and m.group(1) not in FRAMEWORK_PKGS
                    and f"{m.group(1)}_pkg" not in ral_pkgs
                    and f"{m.group(1)}_pkg" not in comp_pkgs):
                warnings.append(f"{rel}: imports {m.group(1)}_pkg which is not in dv.toml duts")
    return errors, warnings


def _check_path(base: Path, tok: str, rel: str, line_no: int, errors: list[str]) -> None:
    if Path(tok).is_absolute():
        errors.append(f"{rel}:{line_no}: absolute path not allowed: {tok}")
        return
    if ".." in Path(tok).parts:
        errors.append(f"{rel}:{line_no}: '..' not allowed: {tok}")
        return
    if any(c in tok for c in "*?["):
        if not list(base.glob(tok)):
            errors.append(f"{rel}:{line_no}: no file matches {tok}")
        return
    if not (base / tok).exists():
        errors.append(f"{rel}:{line_no}: path not found: {tok}")


def lint_design_filelist(path: Path, base: Path) -> tuple[list[str], dict]:
    """返回 (errors, defines)。defines 供 dv build 做与 tb config 的冲突检查。"""
    errors: list[str] = []
    defines: dict[str, str] = {}
    rel = path.as_posix()
    for line_no, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.split("//")[0].split("#")[0].strip()
        if not line:
            continue
        if line.startswith(("+define+", "-define")):
            spec = line[len("+define+"):] if line.startswith("+define+") else line[len("-define"):].strip()
            name, _, value = spec.partition("=")
            if not name:
                errors.append(f"{rel}:{line_no}: malformed define: {line}")
                continue
            defines[name.strip()] = value.strip()
            continue
        if line.startswith("+incdir+"):
            _check_path(base, line[len("+incdir+"):], rel, line_no, errors)
            continue
        try:
            tokens = shlex.split(line)
        except ValueError as e:
            errors.append(f"{rel}:{line_no}: cannot parse line: {e}")
            continue
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in ("-v", "-y"):
                i += 1
                if i >= len(tokens):
                    errors.append(f"{rel}:{line_no}: {tok} without a path")
                else:
                    _check_path(base, tokens[i], rel, line_no, errors)
            elif tok.startswith(("-", "+")):
                if not tok.startswith(ALLOWED_FILELIST_OPTS):
                    errors.append(f"{rel}:{line_no}: option not allowed in design filelist: {tok}")
            else:
                _check_path(base, tok, rel, line_no, errors)
            i += 1
    return errors, defines


def lint_filelists(root: Path, designs: list[dict],
                   components: list[dict] | None = None) -> tuple[list[str], dict]:
    errors: list[str] = []
    defines: dict[str, dict] = {}
    for d in designs:
        base = root / d["path"]
        fl = design_filelist(base, d["name"])
        if not fl.is_file():
            errors.append(f"design {d['name']}: {fl} not found")
            continue
        errs, defs = lint_design_filelist(fl, base)
        errors += [f"design {d['name']}: {e}" for e in errs]
        defines[d["name"]] = defs
    for c in components or []:
        fl = component_dir(root, c) / c.get("filelist", "")
        if not fl.is_file():
            errors.append(f"component {c.get('name')}: {fl} not found")
            continue
        errs, _ = lint_design_filelist(fl, fl.parent)
        errors += [f"component {c.get('name')}: {e}" for e in errs]
    return errors, defines


def _c_linkage_ok(text: str, name: str) -> bool:
    """DPI 可见符号必须保持 C linkage：声明/定义行带 DVSTACK_C_API，或文件整体在 extern "C" 里。"""
    if any(name in ln and "DVSTACK_C_API" in ln for ln in text.splitlines()):
        return True
    return bool(re.search(r'extern\s+"C"\s*\{', text))


def lint_c_cases(root: Path, dut: str) -> tuple[list[str], list[str]]:
    """C 辅助 case 的可移植性与入口符号契约；文本级检查，不做语义分析。"""
    errors: list[str] = []
    warnings: list[str] = []
    base = root / "c_cases" / dut
    selftest = base / "selftest"
    cases = sorted(p.name for p in selftest.iterdir() if p.is_dir()) if selftest.is_dir() else []
    c_test_dir = root / "tests" / dut / "c"
    sv_files = user_files(root, dut)
    imported: set[str] = set()
    for p in sv_files:
        imported |= set(DPI_IMPORT_RE.findall(strip_comments(p.read_text())))

    # C4：import "DPI-C" 只允许在 tb/<dut>/** 与 tests/<dut>/c/**
    for p in sv_files:
        if DPI_IMPORT_RE.search(strip_comments(p.read_text())) and not (
                _under(p, root / "tb" / dut) or _under(p, c_test_dir)):
            errors.append(f"{_rel(root, p)}: import \"DPI-C\" is only allowed in tb/{dut}/** "
                          f"and tests/{dut}/c/**")

    # 每个 c case 都要有自检查 C 入口，否则桥会一直等到仿真超时
    for sv in sorted(c_test_dir.glob("*.sv")) if c_test_dir.is_dir() else []:
        if not (selftest / sv.stem / f"{sv.stem}.c").is_file():
            errors.append(f"{_rel(root, sv)}: missing c_cases/{dut}/selftest/{sv.stem}/{sv.stem}.c")

    if not base.is_dir():
        return errors, warnings

    c_files = sorted(base.rglob("*.c"))
    shared = root / "c_cases" / SHARED_DIR_NAME
    shared_files = ([*sorted(shared.rglob("*.c")), *sorted(shared.rglob("*.h"))]
                    if shared.is_dir() else [])
    texts = {p: strip_comments(p.read_text())
             for p in [*c_files, *sorted(base.rglob("*.h")), *shared_files]}

    # C1 / C2：可移植性
    for p, text in texts.items():
        rel = _rel(root, p)
        for inc in C_INCLUDE_RE.findall(text):
            name = Path(inc).name
            if name.startswith("verilated") or name in SIM_HEADERS:
                errors.append(f"{rel}: simulator header not allowed in c_cases: {inc}")
        if C_MAIN_RE.search(text):
            errors.append(f"{rel}: main() is not allowed in c_cases; the entry is <case>_main")

    # C3：selftest 目录名 = case 名，入口符号存在，SV 侧 case 文件存在
    for case in cases:
        rel_dir = _rel(root, selftest / case)
        m = CASE_RE.match(case)
        if not m or m["kind"] != "c" or m["dut"] != dut:
            errors.append(f"{rel_dir}: directory name must be a c case of {dut} "
                          f"(<dut>_tp<nn>_<mm>_c_<idx>)")
            continue
        src = selftest / case / f"{case}.c"
        if not src.is_file():
            errors.append(f"{rel_dir}: missing {case}.c")
        elif not re.search(rf"\bint\s+{case}_main\s*\(", texts[src]):
            errors.append(f"{_rel(root, src)}: entry int {case}_main(void) not found")
        sv = c_test_dir / f"{case}.sv"
        if not sv.is_file():
            errors.append(f"{rel_dir}: missing tests/{dut}/c/{case}.sv")

    # C6：DPI 可见符号必须带 C linkage（.c 可能被 C++ 编译器编译）
    for sym in sorted(imported | {f"{c}_main" for c in cases}):
        hits = [p for p, t in texts.items() if re.search(rf"\b{sym}\s*\(", t)]
        if hits and not any(_c_linkage_ok(texts[p], sym) for p in hits):
            errors.append(f"{_rel(root, hits[0])}: {sym} is DPI-visible and must keep C linkage "
                          f"(declare it with DVSTACK_C_API from dvstack_c_plat.h)")

    # C7：入口符号只属于 selftest；_shared 是跨 dut 复用的驱动代码
    for p in sorted(shared.rglob("*.c")) if shared.is_dir() else []:
        if re.search(r"(?m)^\s*int\s+\w+_main\s*\(", texts[p]):
            errors.append(f"{_rel(root, p)}: _main entry is only allowed in "
                          f"c_cases/{dut}/selftest/<case>/")

    # C5：golden 里的函数没被任何 tb DPI import 用到
    golden = base / "golden"
    for p in sorted(golden.rglob("*.c")) if golden.is_dir() else []:
        names = {n for n in C_DEF_RE.findall(texts[p]) if n not in C_KEYWORDS}
        if not names or not (names & imported):
            warnings.append(f"{_rel(root, p)}: no function is imported via DPI-C in tb/{dut}/")
    return errors, warnings
