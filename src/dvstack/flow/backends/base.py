from pathlib import Path

from .. import FlowError


class Backend:
    """仿真器后端：编译/运行命令、产物路径、波形开关。VCS 为签核后端，Verilator 为本机冒烟后端。"""

    name = ""
    tool_group = "simulators"
    wave_tool = "surfer"
    coverage_supported = False
    c_supported = False
    # uvm_reg 的 HDL backdoor 走 uvm_hdl（DPI）；不支持时 dv build 会加 +define+DVSTACK_NO_HDL_BACKDOOR
    hdl_backdoor_supported = False

    def __init__(self, toolchain: dict):
        self.toolchain = toolchain

    def uvm_lines(self, root: Path, lock: dict) -> list[str]:
        """files.f 最前面的 UVM 部分（uvm_pkg 与其编译开关）。"""
        raise NotImplementedError

    def param_args(self, params: dict) -> list[str]:
        raise NotImplementedError

    def build_cmd(self, build_dir: Path, files_f: Path, top: str, params: dict) -> list[str]:
        raise NotImplementedError

    def binary(self, build_dir: Path, top: str) -> Path:
        raise NotImplementedError

    def run_cmd(self, binary: Path, plusargs: list[str]) -> list[str]:
        return [str(binary), *plusargs]

    def seed_args(self, seed: int) -> list[str]:
        """仿真器全局 RNG 种子；不设则用户代码里的 $urandom 不随 --seed 变化。"""
        raise NotImplementedError

    def wave_file(self, run_dir: Path) -> Path:
        raise NotImplementedError

    def wave_source(self, top: str) -> str:
        """由 dv build 生成并 bind 到 top 的波形模块；只有传 +DV_WAVE 时才落盘。"""
        raise NotImplementedError

    def wave_plusarg(self, wave: Path) -> str:
        return f"+DV_WAVE={wave}"

    def exit_source(self, top: str, cov: bool = False) -> str:
        """由 dv build 生成并 bind 到 top 的退出模块；空串表示不需要。"""
        return ""

    def _no_coverage(self) -> FlowError:
        return FlowError(f"{self.name} 后端未实现覆盖率收敛；dv coverage 目前只支持 verilator")

    def require_coverage(self) -> None:
        if not self.coverage_supported:
            raise self._no_coverage()

    def coverage_build_args(self, build_dir: Path) -> list[str]:
        """cov 变体追加到 build_cmd 的参数（采集开关 + 生成的 helper 源）。"""
        raise self._no_coverage()

    def coverage_sources(self, top: str) -> list[tuple[str, str]]:
        """cov 变体额外生成到 build 目录的源文件：[(文件名, 内容)]。"""
        return []

    def coverage_plusarg(self, path: Path) -> str:
        raise self._no_coverage()

    def coverage_db(self, run_dir: Path) -> Path:
        """per-run 原生 DB 路径；dv 只读不改写。"""
        raise self._no_coverage()

    def coverage_points(self, db_paths: list[Path], root: Path) -> list:
        """原生 DB → dv 的归一化点列表（f 相对 repo root）。"""
        raise self._no_coverage()

    def coverage_merge(self, points: list, out: Path) -> Path:
        """把 dv 的点列表写回原生 DB 形态。"""
        raise self._no_coverage()

    def _no_c(self) -> FlowError:
        return FlowError(f"{self.name} 后端未实现 C 辅助 case")

    def require_c(self) -> None:
        if not self.c_supported:
            raise self._no_c()

    def c_build_args(self, sources: list[Path], include_dirs: list[Path]) -> list[str]:
        """C 源与 include 目录追加到 build_cmd 的参数；C 源不进 files.f。"""
        raise self._no_c()
