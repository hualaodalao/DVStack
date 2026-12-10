import re
import shlex
from pathlib import Path

from .config import design_filelist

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


def strip_comments(text: str) -> str:
    return COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def user_files(root: Path, dut: str) -> list[Path]:
    return sorted((root / "tb" / dut).rglob("*.sv")) + sorted((root / "tests" / dut).rglob("*.sv"))


def _is_formal(root: Path, path: Path) -> bool:
    parts = path.relative_to(root).parts
    return len(parts) >= 3 and parts[0] == "tests" and parts[2] == "formal"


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
            if m.group(1) not in duts and m.group(1) not in FRAMEWORK_PKGS:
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


def lint_filelists(root: Path, designs: list[dict]) -> tuple[list[str], dict]:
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
    return errors, defines
