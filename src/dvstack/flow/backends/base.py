from pathlib import Path


class Backend:
    """仿真器后端：编译/运行命令、产物路径、波形开关。VCS 为签核后端，Verilator 为本机冒烟后端。"""

    name = ""
    tool_group = "simulators"
    wave_tool = "surfer"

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

    def wave_file(self, run_dir: Path) -> Path:
        raise NotImplementedError

    def wave_source(self, top: str) -> str:
        """由 dv build 生成并 bind 到 top 的波形模块；只有传 +DV_WAVE 时才落盘。"""
        raise NotImplementedError

    def wave_plusarg(self, wave: Path) -> str:
        return f"+DV_WAVE={wave}"

    def exit_source(self, top: str) -> str:
        """由 dv build 生成并 bind 到 top 的退出模块；空串表示不需要。"""
        return ""
