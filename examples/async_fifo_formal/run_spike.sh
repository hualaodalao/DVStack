#!/usr/bin/env bash
# 四条腿对比实验：helper 数量伸缩 × 引擎（bmc / k-induction / PDR）× 变异注入。
# 用法：
#   ./run_spike.sh              # 跑全部
#   ./run_spike.sh bmc pdr      # 只跑任务名含 bmc / pdr 的
# 结果追加到 results.tsv；每个任务的 sby 与日志落在 work/。
set -u
cd "$(dirname "$0")"

# ADDR_W=4 / DEPTH=30 时 smtbmc z3 16 分钟只走到 step 26；3 / 20 是能跑完的配置
ADDR_W=${ADDR_W:-3}
DATA_W=${DATA_W:-8}
DEPTH=${DEPTH:-20}
# PDR 在这个设计上不收敛（实测 h0 跑了 23 分钟才出下一个反例），必须封顶
PDR_TIMEOUT=${PDR_TIMEOUT:-900}
# sby 的 abc/aiger 引擎子进程用系统 python，找不到 sby 自带的 click
export PYTHONPATH=/opt/homebrew/Cellar/sby/0.71/libexec/lib/python3.15/site-packages${PYTHONPATH:+:$PYTHONPATH}
RTL=rtl/async_fifo.sv
PROPS=formal/async_fifo_props.svh

mkdir -p work
[ -f results.tsv ] || printf 'task\tmode\tengine\thelpers\trtl_define\tharness_param\tstatus\tseconds\n' > results.tsv

now() { python3 -c 'import time; print(f"{time.time():.2f}")'; }

run() {
  local task=$1 mode=$2 engine=$3 nh=$4 def=$5 hparam=$6 to=${7:-}
  local sby=work/$task.sby
  {
    echo "[options]"
    echo "multiclock on"
    echo "aigsmt z3"
    echo "mode $mode"
    [ "$mode" = bmc ] && echo "depth $DEPTH"
    [ -n "$to" ] && echo "timeout $to"
    echo
    echo "[engines]"
    echo "$engine"
    echo
    echo "[script]"
    echo "read_verilog -formal -sv -DFORMAL ${def:+-D$def} $(basename "$RTL")"
    echo "chparam -set ADDR_W $ADDR_W -set DATA_W $DATA_W -set NHELPERS $nh $hparam async_fifo"
    echo "prep -top async_fifo"
    echo
    echo "[files]"
    echo "$RTL"
    echo "$PROPS"
  } > "$sby"

  local t0 t1 status
  t0=$(now)
  sby -f "$sby" > "work/$task.log" 2>&1
  local rc=$?
  t1=$(now)
  if grep -q 'DONE (PASS' "work/$task.log"; then status=PASS
  elif grep -q 'DONE (FAIL' "work/$task.log"; then status=FAIL
  elif grep -q 'DONE (TIMEOUT' "work/$task.log"; then status=TIMEOUT
  elif grep -q 'DONE (UNKNOWN' "work/$task.log"; then status=UNKNOWN
  elif grep -q 'DONE (ERROR' "work/$task.log"; then status=ERROR
  else status=RC$rc; fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' \
    "$task" "$mode" "$engine" "$nh" "${def:--}" "${hparam:--}" "$status" \
    "$(python3 -c "print(f'{$t1-$t0:.1f}')")" | tee -a results.tsv
}

filter=${*:-}
want() { [ -z "$filter" ] && return 0; for f in $filter; do [[ $1 == *"$f"* ]] && return 0; done; return 1; }

# ---- 腿 1/2：helper 数量对求解时间的影响 ----
for nh in 0 5 10 20; do
  want "bmc_h$nh"  && run "bmc_h$nh"  bmc   "smtbmc z3"              "$nh" "" ""
  want "ind_h$nh"  && run "ind_h$nh"  prove "smtbmc --induction z3"  "$nh" "" ""
  want "pdr_h$nh"  && run "pdr_h$nh"  prove "abc pdr"                "$nh" "" "" "$PDR_TIMEOUT"
done

# ---- 腿 4：注入变异，看各路线给出什么 ----
# M1 性质写强一格（OCC_BOUND = DEPTH-1），设计本身没问题
want bmc_mut_prop && run bmc_mut_prop bmc "smtbmc z3" 0 "" "-set MUT_PROP 1"
# M2 RTL 注入真实 bug：full 判据少取反一位 → 溢出
want bmc_bug_full && run bmc_bug_full bmc "smtbmc z3" 0 "SPIKE_BUG_FULL" ""
