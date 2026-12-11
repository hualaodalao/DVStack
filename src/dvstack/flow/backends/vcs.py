from pathlib import Path

from ..config import plusarg_value
from .base import Backend


class VcsBackend(Backend):
    """签核后端。本机无 VCS，命令按 VCS 手册写成，未在 DvStack 内验证。"""

    name = "vcs"
    wave_tool = "verdi"
    c_supported = True
    hdl_backdoor_supported = True

    def uvm_lines(self, root: Path, lock: dict) -> list[str]:
        # -ntb_opts uvm-1.2 自带 uvm_pkg，无需在 files.f 里列。
        return []

    def param_args(self, params: dict) -> list[str]:
        return [f"-pvalue+{k}={plusarg_value(v)}" for k, v in params.items()]

    def build_cmd(self, build_dir: Path, files_f: Path, top: str, params: dict) -> list[str]:
        return [
            "vcs", "-full64", "-sverilog", "-ntb_opts", "uvm-1.2",
            "-debug_access+all",
            "-top", top,
            "-o", str(build_dir / "simv"),
            "-f", str(files_f),
            *self.param_args(params),
        ]

    def binary(self, build_dir: Path, top: str) -> Path:
        return build_dir / "simv"

    def seed_args(self, seed: int) -> list[str]:
        return [f"+ntb_random_seed={seed or 1}"]

    def wave_file(self, run_dir: Path) -> Path:
        return run_dir / "trace.fsdb"

    def wave_source(self, top: str) -> str:
        return (
            "module dvstack_wave_dump;\n"
            "  string f;\n"
            "  initial begin\n"
            '    if ($value$plusargs("DV_WAVE=%s", f)) begin\n'
            "      $fsdbDumpfile(f);\n"
            f"      $fsdbDumpvars(0, {top});\n"
            "    end\n"
            "  end\n"
            "endmodule\n"
            f"bind {top} dvstack_wave_dump u_dvstack_wave_dump();\n"
        )

    def c_build_args(self, sources: list[Path], include_dirs: list[Path]) -> list[str]:
        cflags = " ".join([*(f"-I{d}" for d in include_dirs), "-pthread"])
        return [*(str(s) for s in sources), "-CFLAGS", cflags, "-LDFLAGS", "-pthread"]
