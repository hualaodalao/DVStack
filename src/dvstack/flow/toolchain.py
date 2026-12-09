import shlex
import shutil
import subprocess

import yaml

from . import FlowError
from .config import PKG_DIR


def load_toolchain() -> dict:
    return yaml.safe_load((PKG_DIR / "toolchain.yaml").read_text())


def tool_output(check: str) -> str | None:
    argv = shlex.split(check)
    if not argv or shutil.which(argv[0]) is None:
        return None
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = (r.stdout or r.stderr).strip()
    return out.splitlines()[0] if out else ""


def verify(group: str, name: str, strict: bool = False) -> str:
    """校验本次命令用到的工具：缺失即报错，版本不符在 --strict 下报错、否则告警。"""
    entry = load_toolchain().get(group, {}).get(name)
    if entry is None:
        raise FlowError(f"{group}.{name} is not registered in toolchain.yaml")
    check = entry.get("check")
    if not check:
        return ""
    out = tool_output(check)
    if out is None:
        role = " (signoff simulator)" if entry.get("role") == "signoff" else ""
        raise FlowError(f"tool not found: {check}{role}")
    want = str(entry.get("version", "TBD"))
    if want != "TBD" and want not in out:
        msg = f"{name} version mismatch: toolchain.yaml wants {want}, got '{out}'"
        if strict:
            raise FlowError(msg)
        print(f"warn: {msg}")
    return out
