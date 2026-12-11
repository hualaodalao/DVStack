import os
from pathlib import Path

from .. import FlowError
from ..config import plusarg_value
from .base import Backend

# 三条退出路径都要落盘：正常 $finish 由 main 写 coverageFilename()；$fatal 不跑 final，
# 只跑 Verilated::addExitCb 回调；final 里的 _exit 绕过一切回调与 main 写出。
COV_CPP = """#include "verilated.h"
#include "verilated_cov.h"

#include <string>

static std::string g_path;

static void dvstack_cov_exit_cb(void*) { VerilatedCov::write(g_path); }

extern "C" void dvstack_cov_register(const char* path) {
    g_path = path;
    Verilated::threadContextp()->coverageFilename(path);
    Verilated::addExitCb(dvstack_cov_exit_cb, nullptr);
}

extern "C" void dvstack_write_coverage(const char* path) {
    VerilatedCov::write(std::string(path));
}
"""


class VerilatorBackend(Backend):
    name = "verilator"
    wave_tool = "surfer"
    coverage_supported = True
    c_supported = True
    # 固定 +define+UVM_NO_DPI，uvm_hdl 只有 fatal stub
    hdl_backdoor_supported = False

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

    def seed_args(self, seed: int) -> list[str]:
        # +verilator+seed+0 会让 Verilator 随机取种子而不可复现，dv 的 seed 从 1 起，这里兜住 0
        return [f"+verilator+seed+{seed or 1}"]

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

    def exit_source(self, top: str, cov: bool = False) -> str:
        # 5.050 的 VlProcess::t_currentp 会指向已析构进程，退出析构阶段 heap 已被破坏而可能 abort。
        # final 块在主循环结束、最后一拍波形已落盘之后执行，此时直接退出即可跳过 C++ 析构。
        src = (
            "module dvstack_exit;\n"
            "  import dvstack_pkg::dvstack_metrics;\n"
            '  import "DPI-C" function void _exit(input int status);\n'
        )
        if cov:
            src += (
                '  import "DPI-C" function void dvstack_cov_register(input string path);\n'
                '  import "DPI-C" function void dvstack_write_coverage(input string path);\n'
                "  string cov_file;\n"
                "  initial begin\n"
                '    if (!$value$plusargs("DV_COV=%s", cov_file)) cov_file = "coverage.dat";\n'
                "    dvstack_cov_register(cov_file);\n"
                "  end\n"
                "  final begin\n"
                "    dvstack_write_coverage(cov_file);\n"
                "    if (dvstack_metrics::exit_status >= 0) begin\n"
                "      $dumpflush;\n"
                "      $fflush;\n"
                "      _exit(dvstack_metrics::exit_status);\n"
                "    end\n"
                "  end\n"
                "endmodule\n"
            )
        else:
            src += (
                "  final begin\n"
                "    if (dvstack_metrics::exit_status >= 0) begin\n"
                "      $dumpflush;\n"
                "      $fflush;\n"
                "      _exit(dvstack_metrics::exit_status);\n"
                "    end\n"
                "  end\n"
                "endmodule\n"
            )
        return src + f"bind {top} dvstack_exit u_dvstack_exit();\n"

    def coverage_build_args(self, build_dir: Path) -> list[str]:
        # helper .cpp 必须与 --coverage 同进同出：无 --coverage 时 VerilatedCov::write 链接失败。
        return ["--coverage", str(build_dir / "dvstack_cov.cpp")]

    def coverage_sources(self, top: str) -> list[tuple[str, str]]:
        return [("dvstack_cov.cpp", COV_CPP)]

    def coverage_plusarg(self, path: Path) -> str:
        return f"+DV_COV={path}"

    def coverage_db(self, run_dir: Path) -> Path:
        return run_dir / "coverage.dat"

    def coverage_points(self, db_paths: list[Path], root: Path) -> list:
        from ...coverage import dat

        points: list = []
        for p in db_paths:
            points += dat.read_dat(p)
        return dat.normalize(points, root)

    def coverage_merge(self, points: list, out: Path) -> Path:
        from ...coverage import dat

        return dat.write_dat(points, out)

    def c_build_args(self, sources: list[Path], include_dirs: list[Path]) -> list[str]:
        # Verilator 用 $(CXX) 编译 .c，因此需要 -pthread 与 C linkage 宏（见 hdl/c/dvstack_c_plat.h）
        cflags = " ".join([*(f"-I{d}" for d in include_dirs), "-pthread"])
        return [*(str(s) for s in sources), "-CFLAGS", cflags, "-LDFLAGS", "-pthread"]
