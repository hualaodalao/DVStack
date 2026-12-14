---
name: dvstack-debug
description: Root-cause a DvStack simulation failure from its log, waveform and RTL source - classify crash/timeout/fail/mismatch, extract the first UVM_ERROR, reproduce with waveform, parse VCD or FSDB with the bundled read-only wave_probe.py, and map hierarchical names back to RTL files. Use when a testcase FAILs, a regression job is bad, a simulation hangs or crashes, a scoreboard or checker reports mismatches, a C case never reports status, or the user asks to debug a waveform or find why a signal has the wrong value.
---

# DvStack debug

Locate the root cause; do not fix code here. Output a conclusion plus the next step. Changing tb or
cases is `dvstack-tb`; changing RTL needs a design-level plan approved first.

## The locate flow

1. **Classify** the failure kind.
2. **Take the first error**, not the last one.
3. **Reproduce** with a waveform.
4. **Read the waveform** with the probe (agents cannot use a GUI viewer).
5. **Map back to RTL/tb source**.
6. **Report**: failure class, first error, reproduction command, suspected file/signal, next step.

Details per step: `references/log.md`, `references/wave.md`, `references/rtl.md`,
`references/failure-modes.md`.

## 1. Classify

From `regress/results/<run_id>/summary.json` (per job) or a single run's `result.yaml`:

| Field | Meaning |
|---|---|
| `kind` | `pass` / `fail` / `crash` (no `DV_RESULT` line) / `timeout` |
| `verdict` | `ok` when `kind == expect`, else `bad` — a negative case with `expect: fail` is **ok** when it fails |
| `reason` | e.g. `no DV_RESULT line in sim.log`, `c case did not report DV_STATUS_PASS` |
| `error_id`, `error_msg`, `error_line` | first UVM_ERROR/FATAL id, message, full line |
| `cluster` | failure signature; identical signatures are one root cause |
| `compared`, `mismatches`, `uvm_errors`, `c_status` | in `result.yaml` |

Check `verdict` before debugging: an expected-fail job is not a bug.

## 2. First error

`sim.log` holds stdout+stderr. The framework's triage takes the **first** `UVM_ERROR`/`UVM_FATAL`
(with its `[id]`); if there is none it falls back to a crash line (`%Error`, `%Fatal`, `Fatal`,
`Segmentation fault`, `Aborted`, assertion failure, `command not found`).

```sh
grep -n -m5 -E "UVM_(ERROR|FATAL)|%Error|%Fatal|Segmentation fault|Assertion" \
  regress/results/runs/<dut>/<cfg>/<test>_s<seed>/sim.log
```

Later errors are usually cascade. In a regression, `report.md` groups jobs by cluster — debug one
representative per cluster, starting with the largest.

## 3. Reproduce with waveform

```sh
dv run -t <case> --config <cfg> --seed <s> --wave          # single case
dv regress --only-failed <run_id> --wave-on-fail           # only the bad jobs, with waveform
```

The waveform lands in the run directory: `trace.vcd` (Verilator) or `trace.fsdb` (VCS, unverified).
`dv wave --run-dir <dir>` opens a GUI viewer — that is for humans, not for an agent.

## 4. Read the waveform

`scripts/wave_probe.py` is read-only: it never modifies the repo or a run directory. The only file
it may write is a converted intermediate VCD in a temporary directory.

```sh
P=skills/dvstack-debug/scripts/wave_probe.py
python3 $P <run_dir>/trace.vcd --timescale
python3 $P <run_dir>/trace.vcd --list --filter 'valid|ready|addr'
python3 $P <run_dir>/trace.vcd --edges top.u_dut.valid
python3 $P <run_dir>/trace.vcd --at 1520 --signals top.u_dut.valid,top.u_dut.addr
python3 $P <run_dir>/trace.vcd --window 1500 1600 --scope top.u_dut --json
```

Formats: **VCD** parsed with the standard library (zero dependencies). **FSDB** converted on demand
with Verdi `fsdb2vcd`, pushing `--scope` / `--signals` / `--level` / `--window` down so only the
needed slice is converted; requires Verdi on the machine. **FST/GHW** need the optional `pywellen`
and are not implemented yet — the probe says so explicitly.

Times are VCD ticks for a VCD file (check `--timescale` first); for FSDB, `--window` is in
`--time-unit` (default ns) and is normalized after conversion. Always select signals — a value
query over a full dump is rejected. `--max-events` caps work and reports `TRUNCATED`.

FSDB specifics, caching and the server-side checklist: `references/wave.md`.

## 5. Map back to source

- `build/<dut>/<cfg>/files.f` is the merged compile list with absolute paths and the fixed section
  order — it tells you which file a module came from.
- RTL lives in `.dv/designs/<name>/` (fetched by `dv sync`) or the local `path` registered in
  `dv.toml`; the design's own list is `filelists/<name>.dv.f`.
- A hierarchical name in an error (`top.u_dut.u_fifo.wr_ptr`) maps to instance names in the wrapper
  `tb/<dut>/wrappers/<dut>_wrap.sv` and the RTL modules; UVM paths (`uvm_test_top.env.agt.mon`)
  map to tb classes instead.
- Formal counterexamples: the formal report lists `engine_*/trace*.vcd`; the harness is
  `build/<dut>/<cfg>/formal/<case>/harness.sv`.

Details: `references/rtl.md`.

## 6. Report

State: failure class, the first error line with its timestamp, the exact reproduction command, the
signal/time where expectation and reality diverge, the suspected file, and the next step. If the
cause is in tb, hand off to `dvstack-tb`; if it is in RTL, propose a design-level plan — do not edit
RTL as part of debugging.

## Manuals

`docs/c_case_guide.md` §7 (`排错`), `docs/soc_guide.md` §8 (`限制与排查`), `docs/vip_guide.md` §6,
`docs/ral_guide.md` §5 (`排查清单`), `docs/design_onboarding.md` §6 (`常见报错对照`),
`docs/formal_guide.md` §6.
