import os
from pathlib import Path

from .. import FlowError
from ..config import plusarg_value
from .base import Backend


class VerilatorBackend(Backend):
    name = "verilator"
    wave_tool = "surfer"

    def uvm_lines(self, root: Path, lock: dict) -> list[str]:
        uvm = lock.get("uvm")
        if not uvm:
            raise FlowError("dv.lock has no [uvm] entry; run `dv sync`")
        src = (root / uvm["path"] / "src").resolve()
        pkg = src / "uvm_pkg.sv"
        if not pkg.is_file():
            raise FlowError(f"UVM source not found at {pkg}; run `dv sync`")
        return ["+define+UVM_NO_DPI", f"+incdir+{src}", str(pkg)]

    def param_args(self, params: dict) -> list[str]:
        return [f"-G{k}={plusarg_value(v)}" for k, v in params.items()]

    def build_cmd(self, build_dir: Path, files_f: Path, top: str, params: dict) -> list[str]:
        jobs = str(min(4, os.cpu_count() or 1))
        return [
            "verilator", "--binary", "-j", jobs,
            "-Wno-fatal", "-Wno-lint", "-Wno-width",
            "--assert",
            "--trace",
            "--top-module", top,
            "--Mdir", str(build_dir / "obj_dir"),
            "-o", f"V{top}",
            "-f", str(files_f),
            *self.param_args(params),
        ]

    def binary(self, build_dir: Path, top: str) -> Path:
        return build_dir / "obj_dir" / f"V{top}"

    def wave_file(self, run_dir: Path) -> Path:
        # 本机 Verilator 缺 lz4 头，--trace-fst 不可用，统一落 VCD（surfer 可直接打开）。
        return run_dir / "trace.vcd"

    def wave_source(self, top: str) -> str:
        return (
            "module dvstack_wave_dump;\n"
            "  string f;\n"
            "  initial begin\n"
            '    if ($value$plusargs("DV_WAVE=%s", f)) begin\n'
            "      $dumpfile(f);\n"
            "      $dumpvars;\n"
            "    end\n"
            "  end\n"
            "endmodule\n"
            f"bind {top} dvstack_wave_dump u_dvstack_wave_dump();\n"
        )

    def exit_source(self, top: str) -> str:
        # 5.050 的 VlProcess::t_currentp 会指向已析构进程，退出析构阶段 heap 已被破坏而可能 abort。
        # final 块在主循环结束、最后一拍波形已落盘之后执行，此时直接退出即可跳过 C++ 析构。
        return (
            "module dvstack_exit;\n"
            "  import dvstack_pkg::dvstack_metrics;\n"
            '  import "DPI-C" function void _exit(input int status);\n'
            "  final begin\n"
            "    if (dvstack_metrics::exit_status >= 0) begin\n"
            "      $dumpflush;\n"
            "      $fflush;\n"
            "      _exit(dvstack_metrics::exit_status);\n"
            "    end\n"
            "  end\n"
            "endmodule\n"
            f"bind {top} dvstack_exit u_dvstack_exit();\n"
        )
