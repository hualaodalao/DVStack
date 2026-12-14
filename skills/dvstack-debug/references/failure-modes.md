# Failure modes: evidence, cause, next step

Read `references/log.md` first to classify. This table maps a class to the usual causes and the
check that confirms one. Confirm before concluding — several causes produce identical symptoms.

## crash — no DV_RESULT line

| Evidence in `sim.log` | Usual cause | Check |
|---|---|---|
| `%Error` at the top, before any UVM banner | elaboration/compile problem | read the first `%Error`; `dv lint`, then `verilator --lint-only -Wall` |
| `UVM_FATAL` in build/connect phase | null cfg/vif, wrong parent, missing component | the fatal text names the component; e.g. a monitor not created by a `dvstack_agent_base #(T,T)`, or an agent created outside `create_components()` |
| `UVM_FATAL` about `backdoor` | backend has no DPI | Verilator is fixed at `+define+UVM_NO_DPI`; use frontdoor |
| `Segmentation fault` / `Aborted` | null virtual interface use, or a C-side crash | check vif assignment; for c cases check the entry symbol and linkage |
| `command not found` | toolchain not installed | `dv --version`, toolchain check |

## timeout — the simulation never finished

| Cause | Confirming check |
|---|---|
| `wait(<expr with a function call>)` hangs on Verilator | grep the tb for `wait(`; replace with a clocked poll loop |
| frontdoor hang: auto item recording disabled | grep for `disable_auto_item_recording`; remove it |
| reset never released | `dvstack_clk_rst_if` defaults `+DV_CLK_NS=10`, `+DV_RST_NS=100`; check the clock toggles and `rst_n` rises in the waveform |
| objection never dropped | a sequence or bridge that never returns; the base test owns run_phase objections, user code must not raise its own without dropping |
| C thread never finishes | `c_status` stays -1/0; the C entry must call `dv_status`, and a polling loop must be bounded |
| drain time too short/long | `cfg.drain_time_ns`; observations arriving after drop are lost |

Use `--edges` on `clk` and `rst_n` first: no clock edges means the problem is before any protocol.

## fail — mismatches > 0

| Evidence | Usual cause | Check |
|---|---|---|
| `NO_EXP` from a scoreboard | passive observation fed an in-order expected queue | use `dvstack_checker_base` instead (`skills/dvstack-tb/references/soc.md`) |
| first mismatch plausible, then a flood of unrelated ones | checker model stopped advancing after the first failure | the model must keep updating shadows; only the first reason is recorded |
| read data mismatch with several transactions in flight | expected order != completion order | batch adjacent same-direction transactions, or compare per ID |
| all RAL reads are zero | driver did not write the response back into `req` | `drive_item` must sample read data/error into `req` |
| `maps to same address`, all registers wrong | map created with `UVM_NO_ENDIAN` | call `set_map_endianness(...)` before `lock_model()` |
| write to a read-only register "succeeds" in the mirror | auto-predict skips on `UVM_NOT_OK` | assert `status == UVM_NOT_OK` **and** unchanged mirror |

## fail — uvm_errors > 0, mismatches == 0

Explicit checks or protocol errors reported by user code. Take the first `UVM_ERROR` id and find
that reporter in the tb; the id is the `uvm_error`/`uvm_info` tag, not a file name.

## C case verdicts

| `c_status` | Meaning | Next step |
|---|---|---|
| -1 | never reported | the C entry did not reach `dv_status`; check for an early return or a bounded loop that exited silently |
| 0 | still RUNNING at end | the thread never finished; check the bridge's `wait_tick`/poll path |
| 1 | PASS | — |
| 2 | FAIL | the C self-check failed; its own log output names the failing read/compare |

A c case is FAIL unless `c_status == 1`, even when SV reported PASS — `flow/run.py` enforces this
independently.

## Verilator-specific traps

- Comparing a virtual interface to `null` → C++ ambiguity at compile time.
- `` `uvm_analysis_imp_decl `` inside a class → must be at package scope; entry is `write_<SUFFIX>`.
- A comment starting with `Verilator` → parsed as a metacomment.
- `%f` for time plusargs → read `%s` then `.atoreal()`.
- Parameterized class used before declaration → needs `typedef class`.
- Binary run from `/tmp` → hang/kill on this machine; run under a project directory.
- Coverpoint referencing an outer class member → `%Warning-COVERIGN`, whole group ignored.
- `dv run --wave` intermittently aborts (`rc=-6`), `sim.log` holds only a stack-size warning and
  `trace.vcd` is 0 bytes → upstream Verilator 5.050 heap corruption at UVM startup, **not** a stack
  limit problem (raising the limit does not help). Re-run; if it persists, attach the macOS crash
  report. Measured rates and the crash signature: `references/wave.md`.

## Integration traps

| Symptom | Cause |
|---|---|
| null `drv`/`rsp` handle when connecting | connections were made in `create_components()`; they belong in `connect_extra()` |
| AXI agent passive but no observation | `active = 0` builds no AXI subcomponents; write a tb monitor |
| VIP transaction never reaches the scoreboard | adapter not connected, or `convert()` returned null |
| edited a C header but nothing rebuilt | only `c_cases/<dut>/` and `c_cases/_shared/` enter the build stamp |

## Not a bug

- `verdict == ok` with `kind == fail` and `expect == fail`: a negative case behaving as declared.
- `nondeterministic`: attempts disagreed — a reproducibility problem first, functional second.
- Coverage gaps on Verilator for functional coverage: covergroups are collected on VCS only.

## Manuals

`docs/c_case_guide.md` §7 (`排错`), `docs/soc_guide.md` §8 (`限制与排查`), `docs/vip_guide.md` §6
(`排查清单`), `docs/ral_guide.md` §5 (`排查清单`), `docs/formal_guide.md` §6,
`src/dvstack/hdl/uvm_lib/README.md` (`本机 Verilator 限制`).
