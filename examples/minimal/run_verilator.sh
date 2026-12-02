#!/usr/bin/env bash
# examples/minimal 的 Verilator 冒烟入口（dv build/run 在 S6 落地前的临时脚本）。
# 用法：run_verilator.sh [test] [seed] [cfg]
#   默认 demo_tp01_01_dir_01 1 cfg_example；negative case 用 demo_tp01_02_dir_01（预期退出码非 0）
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../.." && pwd)
PYTHON=${PYTHON:-$ROOT/.venv/bin/python}; [ -x "$PYTHON" ] || PYTHON=python3
DVSTACK_SRC=${DVSTACK_SRC:-$ROOT/src/dvstack}
UVM_SRC=${UVM_SRC:-$HERE/../../.tools/verilator-uvm/src}
VERILATOR=${VERILATOR:-verilator}
TEST=${1:-demo_tp01_01_dir_01}
SEED=${2:-1}
CFG=${3:-cfg_example}
BUILD=$HERE/build/verilator
RES=$HERE/regress/results/${TEST}
LOG=$RES/sim.log

if [ ! -f "$UVM_SRC/uvm_pkg.sv" ]; then
  echo "UVM source not found at $UVM_SRC (set UVM_SRC=...)" >&2
  exit 2
fi

mkdir -p "$BUILD" "$RES"

need_build=0
if [ ! -x "$BUILD/obj_dir/Vdemo_top" ]; then
  need_build=1
elif [ -n "$(find "$HERE/tb" "$HERE/tests" "$HERE/rtl" "$DVSTACK_SRC/hdl/uvm_lib" "$UVM_SRC/uvm_pkg.sv" -type f -newer "$BUILD/obj_dir/Vdemo_top" 2>/dev/null | head -1)" ]; then
  need_build=1
fi

if [ "$need_build" = 1 ]; then
  rm -rf "$BUILD/obj_dir"
  (cd "$DVSTACK_SRC/hdl/uvm_lib" && "$VERILATOR" --binary -j 4 -Wno-fatal -Wno-WIDTH -Wno-IGNOREDRETURN \
      +define+UVM_NO_DPI \
      +incdir+"$UVM_SRC" +incdir+"$DVSTACK_SRC/hdl/uvm_lib/base" +incdir+"$DVSTACK_SRC/hdl/uvm_lib/agent" \
      +incdir+"$DVSTACK_SRC/hdl/uvm_lib/scoreboard" +incdir+"$DVSTACK_SRC/hdl/uvm_lib/coverage" +incdir+"$DVSTACK_SRC/hdl/uvm_lib/vip" \
      +incdir+"$HERE/tb/demo/env" \
      "$UVM_SRC/uvm_pkg.sv" -f "$DVSTACK_SRC/hdl/uvm_lib/uvm_lib.f" \
      "$HERE/tb/demo/top/demo_if.sv" "$HERE/rtl/demo_reg_slave.sv" \
      "$HERE/tb/demo/env/demo_pkg.sv" "$HERE/tb/demo/top/demo_top.sv" \
      "$HERE"/tests/demo/*/*.sv \
      --top-module demo_top --Mdir "$BUILD/obj_dir" -o Vdemo_top) > "$BUILD/verilator.log" 2>&1 || {
    tail -30 "$BUILD/verilator.log"; exit 3; }
fi

N_WRITES=$("$PYTHON" -c "import yaml,sys; print((yaml.safe_load(open(sys.argv[1])) or {}).get('plusargs',{}).get('N_WRITES',4))" "$HERE/tb/demo/configs/$CFG.yaml")

set +e
"$BUILD/obj_dir/Vdemo_top" +UVM_TESTNAME="$TEST" +UVM_SEED="$SEED" +DV_TEST="$TEST" +DV_CFG="$CFG" +DV_SEED="$SEED" \
  +DV_PA_N_WRITES="$N_WRITES" +DV_RESULT_FILE="$RES/result.yaml" > "$LOG" 2>&1
rc=$?
set -e

grep -E "DV_RESULT|UVM_ERROR :|UVM_FATAL :|matched=|mismatch" "$LOG" || true
if grep -q "DV_RESULT:" "$LOG"; then
  echo "result yaml: $RES/result.yaml"
else
  echo "no DV_RESULT line (simulation died early); see $LOG" >&2
fi
exit $rc
