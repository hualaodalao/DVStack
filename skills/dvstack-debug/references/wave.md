# Waveforms: formats, probe, FSDB

`dv wave` opens a GUI viewer (surfer for Verilator, verdi for VCS) — for humans. An agent reads
waveforms with `scripts/wave_probe.py`, which is read-only.

## How a waveform gets written

`dv build` generates `dvstack_wave.sv` and binds it to the top. It dumps only when `+DV_WAVE=<path>`
is passed, which `dv run --wave` / `dv regress --wave` / `--wave-on-fail` do.

| Backend | File | Dump call | Viewer |
|---|---|---|---|
| Verilator | `trace.vcd` | `$dumpfile` + `$dumpvars` (all hierarchy) | surfer |
| VCS (unverified) | `trace.fsdb` | `$fsdbDumpfile` + `$fsdbDumpvars(0, top)` | verdi |

Verilator here cannot produce FST: the build lacks the lz4 header, so `--trace-fst` is unavailable
and the backend always writes VCD. Formal traces are `engine_*/trace*.vcd` under the formal run
directory; the formal report prints the matching `dv wave --file <trace>` command.

## Format support

| Format | Agent path | Status |
|---|---|---|
| VCD | standard-library streaming parser in the probe | verified on real traces |
| FSDB | Verdi `fsdb2vcd` converts the requested slice to VCD, then the same parser | conversion logic unit-tested with a fake converter; **real FSDB unverified** (no Verdi/VCS here) |
| FST / GHW | would need `pywellen` (Python bindings of wellen, the library behind surfer) | **not implemented**; the probe reports the missing dependency |

FSDB is a proprietary binary format; neither wellen nor surfer reads it. Do not attempt to parse the
binary. Two legitimate paths exist: convert with `fsdb2vcd`, or read it through Verdi's FsdbReader
library (`<verdi>/share/FsdbReader/linux64`, C API). The probe's reader interface is meant to take a
direct-read backend later; conversion stays as the fallback.

## Probe usage

```sh
P=skills/dvstack-debug/scripts/wave_probe.py
python3 $P <wave> --timescale                       # 1 tick = ? ns
python3 $P <wave> --list [--filter RE] [--scope S]  # scope tree + signals with widths and ids
python3 $P <wave> --edges <signal>                  # transition times of one signal
python3 $P <wave> --at <t> --signals a,b            # values at t, with last-change time
python3 $P <wave> --window <t0> <t1> --scope S [--json]
```

- Exactly one primary mode; `--window` may also modify `--list`, `--timescale` or `--edges`.
- Value queries require a selector (`--scope`, `--signals` or `--filter`); `--edges` names its own.
- Signal names match by full path or by leaf name, so a leaf name can match several hierarchy
  levels. FSDB-style paths (`/top/dut/sig`) are normalized to VCD paths (`top.dut.sig`).
- Times are VCD ticks. Read `--timescale` first; a `1ns` timescale means ticks are ns.
- `--max-events` (default 2000000) caps parsed events and prints `TRUNCATED`.
- `--json` gives machine-readable output.

Typical sequence: take the error timestamp from `sim.log` → `--edges` on the handshake signal to
find the nearest transition → `--window` around it for the few signals involved → `--at` to compare
expectation and reality at the failing cycle.

## FSDB conversion

The probe finds `fsdb2vcd` via `--fsdb2vcd`, then `PATH`, then `$VERDI_HOME/bin`, then
`$NOVAS_HOME/bin`. If none is found it errors with that hint instead of failing silently.

A selector is **required** for FSDB (`--scope`, `--signals` or `--window`): converting a whole FSDB
can be enormous. The selectors are pushed down to the converter:

```sh
fsdb2vcd TOP.fsdb -o TOP.vcd                                  # whole file (probe refuses this)
fsdb2vcd TOP.fsdb -s /tb/dut/u_digital -level 0 -o slice.vcd   # scope; level 0 includes submodules
fsdb2vcd TOP.fsdb -bt 152385684 -et 163383432 -o part.vcd      # time range, default unit ns
fsdb2vcd TOP.fsdb -s /tb/dut/ADDR /tb/dut/WEN -bt 100 -et 200 -o few.vcd
```

`-level 0` includes submodules, `-level 1` excludes them but still includes internal signals. Time
bounds accept a unit suffix (`s|ms|us|ns|ps|fs`); the probe passes `--time-unit` (default `ns`).
After conversion the window is normalized into VCD ticks using the parsed timescale.

Intermediate files: written only into a temporary directory (`--tmpdir` to choose), deleted after
the query by default. `--keep-converted` keeps it and prints the path; `--cache` reuses a conversion
keyed by file identity plus converter arguments, so repeated queries on the same slice do not
re-convert. Nothing in the repo or in a run directory is ever written.

Known FSDB pitfalls: a too-new FSDB may not open with an older Verdi (the public workaround is
converting with a newer Verdi and, if needed, back with an older `vcd2fsdb`); conversion can drop
information VCD cannot represent (glitches/delta cycles, strengths, memories, reals). When a
converted slice looks suspicious, cross-check in the viewer before concluding a design bug.

## Verified pitfalls on this machine

- **The header's timescale is not the whole story.** The Verilator VCD says `$timescale 1ps`, yet its
  timestamp numbers equal the UVM log times in ns. Measured on `socdemo_tp02_02_c_01`: the first
  `UVM_ERROR` is `@ 1095` and the DMA handshake in the VCD is at `1095` (signals driven at `1085`).
  Cross-check one known event from the log against the waveform before converting any unit.
- **Intermittent SIGABRT with `--wave` is an upstream tool bug, not a stack problem.** Measured on
  `socdemo_tp02_02_c_01`: with `--wave`, 6 aborts in 20 runs (~30%); without `--wave`, 0 in 6.
  Raising the stack soft limit from 8176 KB to 65520 KB did **not** help (3 aborts in 6 at 64 MB).
  An aborting run shows `rc=-6`, `sim.log` containing only
  `%Warning: System has stack size ... may be too small`, a 0-byte `trace.vcd`, and a `result.yaml`
  that was not rewritten — the process dies during UVM startup, before `report_phase`.
  That stack warning is printed at every startup and is a red herring. macOS crash reports
  (`~/Library/Logs/DiagnosticReports/V<top>-*.ips`) all carry one signature:
  `SIGABRT` ← `abort` ← `malloc_zone_error` ← `free_list_checksum_botch`, faulting inside
  `uvm_coreservice_t::get` — heap corruption detected by malloc, in the same Verilator 5.050 family
  as the exit-stage corruption that `dvstack_exit.sv` works around. This one happens at startup, so
  that hook cannot help. Note also that macOS forbids a process raising its own `RLIMIT_STACK` soft
  limit (`setrlimit` returns `EINVAL`); only a shell can set it before exec.
  **What to do:** re-run (it is intermittent); if it persists, attach the crash report and treat it
  as a tool issue. Do not chase the DUT. The real levers are a smaller dumped hierarchy or a
  Verilator upgrade, both outside a debug session.
  On Linux this is **not verified** (measured on macOS only). The corruption is tool-side, so a
  platform change is not a fix; expect a different surface — glibc `free(): invalid pointer` /
  `malloc(): ...` aborts or a plain `SIGSEGV` rather than `malloc_zone_error`. A Linux shell *can*
  raise the stack soft limit before exec, so the macOS restriction above does not apply there.
- **Vector names carry a width suffix** (`addr[9:0]`). The probe matches a selector with or without
  the suffix, by full path or by leaf name; a leaf name can match several hierarchy levels.
- **Query up to the reporting edge, not only at it.** Interface signals are driven on negedge while
  monitors sample posedge, so at the reported time the bus may already show the next transfer. In
  the measured case the conflict write (`we=1`, `addr=0x040`, `wdata=0xe0000000`) is visible at
  `1085`, and the handshake that the checker reports happens at `1095`.

## Server-side checklist (real FSDB, not yet done)

1. `dv regress -l <testlist> --wave-on-fail` on the VCS backend → job directory holds `trace.fsdb`.
2. `python3 $P <job>/trace.fsdb --list --scope /<top>/<dut>` — confirm hierarchy and signal names.
3. `--edges` / `--window` on the failing handshake; compare with the value read in Verdi at the same
   time.
4. Repeat with `--cache` and confirm the second query does not re-convert.
5. Record the Verdi version, converter path and any license requirement; backfill the results into
   `.agent/plan-s13-skills.md` §8.

## Manuals

`docs/framework_spec.md` §7 (tb config), `docs/formal_guide.md` §6 (counterexample traces),
`src/dvstack/flow/backends/verilator.py`, `src/dvstack/flow/backends/vcs.py`.
