# Review checklists and signoff

Source: `docs/review_checklist.md` (seven reviews), `docs/methodology.md` §6, `docs/gate_guide.md`.
A review is complete only when every item is checked; the conclusion is written back as the
testpoint `status`: `draft → reviewed → passing → covered → signed`. `signed` is set by a human —
the gate never writes status back.

## 1. testplan review (before RTL freeze)

- Every spec feature has a `feature` entry whose name matches the spec.
- Every testpoint has one unambiguous sentence of description.
- `priority` set (P0 required for signoff, P1 important, P2 supplementary); the P0 count is manageable.
- `method` chosen, one primary method; formal only for convergent control logic.
- Every testpoint has at least one case, or a property when method is formal.
- `dv testplan check` passes: no orphan case, coverage names match testpoints, configs exist.
- Coverpoints correspond to properties being proved — no coverage for coverage's sake.
- Reuse checked: which testpoints can reuse another DUT's cases or VIPs.

## 2. env review (after the first end-to-end pass)

- test/env/sequence all extend `dvstack_*` bases; hooks only, no phase overrides; `dv lint` passes.
- VIPs explicitly active/passive; interfaces reserved for SoC are exercised in passive mode.
- Scoreboard checks listed: what is compared, when a mismatch is reported, whether it feeds `DV_RESULT`.
- cfg complete: every case-variable item comes from cfg; no plusarg or macro literals in code.
- clock/reset/timeout owned by the base; every case has an explicit end condition, not a timeout.
- Wrapper follows the template; ports match the design top in `filelists/<name>.dv.f`; the wrapper
  only maps ports (no `always`/`initial`/class/plusarg); `<dut>_top` does not instantiate the DUT directly.
- Parameter chain complete: `<dut>_top` parameter → wrapper → DUT; tb config `params:` reaches the
  DUT (check `-G` in `build.log`).
- Bind assertions live in `tb/<dut>/top/` and are listed in `<dut>_tb.f`; an assertion failure does
  not end the simulation by itself.
- At least one case passes end to end and prints `DV_RESULT`.

## 3. code review (per case, before merge)

- File name == case name, matches `<dut>_tp<nn>_<mm>_<kind>_<idx>`, registered in the testplan.
- Added to the right tier's testlist with `tp`.
- Has a self-checking path (scoreboard or explicit checks) — "ran without error" is not a pass.
- No plusarg literals, no macros, no hardcoded paths, no hardcoded seed.
- Sequences start on the virtual sequencer; random variables have sensible constraints.
- New coverage registered in the testpoint's `coverage:`.
- `dv run -t <case>` PASS; a random case passes with at least 3 seeds.

## 4. C case review

- `c_cases/<dut>/selftest/<case>/<case>.c` exists with entry `int <case>_main(void)`; the SV case has
  the same name.
- The verdict is reported with `dv_status(DV_STATUS_PASS|DV_STATUS_FAIL)`; **every** failure path
  reports FAIL.
- C includes only `dvstack_c_plat.h` and its own headers: no simulator headers, no `main`, no
  hardcoded paths.
- Every DPI-visible symbol carries `DVSTACK_C_API`.
- Golden functions are actually imported by `tb/<dut>/` (otherwise lint warns and no numeric
  comparison is happening).
- The bridge implements only the four hooks; expected transactions go to `sb.exp_imp` like a driver's.
- The SV case sets `cfg.is_active = 0`, leaves `run_test_sequence()` empty, raises no objection.
- `dv lint` passes (C1–C7); `dv run` prints `STATUS=PASS` and `result.yaml` has `c_status: 1`.
- A negative self-check was done at least once: break the golden expectation or report FAIL and
  confirm the case FAILs with exit code 1.
- Reusable: no simulator-specific assumptions, so the same C test can run on FPGA/silicon by
  swapping the platform layer.

## 5. formal review (per property)

- Property module name == file name; only `input` ports; port names equal DUT ports or internal
  signals; widths match the DUT.
- Assertions are labelled inside `always @(posedge clk)`; previous-cycle values use explicit
  registers with initial values, not past-sampling system functions.
- Every `assume` is labelled and checked for over-constraint (over-constraint makes a proof vacuous).
- At least one `cover` covers the assertion premise; `dv formal --mode cover` confirms reachability.
- `formal/<dut>.yaml` `top:` matches the design filelist top; negative cases declare `expect:`.
- All `dv formal` jobs `verdict=ok`; `bounded_pass` cases state depth and "not a proof" in the testplan.
- `proved` cases verified in the log (`successful proof by k-induction`, or pdr PASS).
- Counterexamples triaged: a real bug gets an RTL ticket, or it is confirmed negative and keeps
  `expect: cex`.

## 6. coverage review (before each convergence)

- `coverage/<dut>.yaml` `scope` contains only signoff targets (default `design`; UVM source is always
  excluded); every `exclude` has a reason.
- Thresholds match testplan priority: no gaps for P0/P1 coverage entries.
- Covergroups use `with function sample(...)`; coverpoints reference only sample arguments or
  module-level signals; `dv build --cov` shows no `%Warning-COVERIGN`.
- `cover property` carries no `disable iff` (Verilator 5.050 internal error).
- New covergroups/coverpoints registered; the report's "unregistered" section is empty.
- The report's "gaps" section is empty; unhit bins are confirmed as missing cases vs bad coverpoint design.
- Code numbers agree with `verilator_coverage --report summary scoped.dat` (cwd = repo root).
- Cross-config merging only with `--all-configs` after confirming identical point sets.
- PASS before signoff; a FAIL is either fixed by more tests or goes through a traceable waiver.

## 7. signoff review

- `dv gate --list` data sources are exactly the runs being signed (run ids match the reports).
- `signoff/<dut>.yaml` `tier` matches the tier actually run.
- Every waiver has a real reason, a recorder and an approver, and an unexpired `expires`; no zombie
  waivers (no "no matching failing item" warnings).
- Each waiver's `item` matches a failing item in `report.md`, and the reason says why it is not
  being fixed rather than "not done yet".
- `bounded_pass` / `unknown` formal cases either declare `expect` in `formal/<dut>.yaml` or carry a
  waiver stating depth and "not a proof".
- Review gate passes: every testpoint `status` >= `reviewed`.
- `report.md` verdict PASS and exit code 0; `summary.json` archived with the signoff record.

## Gate conditions (dv gate)

| Gate | Condition |
|---|---|
| regress | every job of the tier run `verdict=ok`, and each P0/P1 testpoint with dir/rand/c has at least one ok job |
| coverage | code thresholds met, functional met, no gaps, and every P0/P1 registered coverage entry hit |
| formal | every testplan formal case present in the run and ok; `bounded_pass`/`unknown` need an explicit `expect` or a waiver |
| review | every testpoint `status` >= `reviewed` |

Missing data sources and a stale testlist (sha256 mismatch) are FAIL and **cannot be waived**.
Expired waivers block again. `dv gate` reads existing artifacts only; it never re-runs a tool.
