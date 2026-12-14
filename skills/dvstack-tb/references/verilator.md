# Verilator 5.050 limits and workarounds

Verilator is the verified local backend (`role: local` in `toolchain.yaml`). VCS is the signoff
backend but is **unverified** on this machine. Write code that obeys the limits below; do not
"fix" them by changing framework files.

## Fixed by dv build

`src/dvstack/flow/backends/verilator.py` compiles with:

```
verilator --binary -j <n> -Wno-fatal -Wno-lint -Wno-width --assert --trace
          --top-module <dut>_top --Mdir build/<dut>/<cfg>/obj_dir -o V<dut>_top
          -f build/<dut>/<cfg>/files.f -G<Param>=<value> ...
```

and always prepends `+define+UVM_NO_DPI` plus the UVM source from `dv.lock`. Consequences:

- `-Wno-lint -Wno-fatal` means **an unconnected DUT port can compile silently**. Cross-check with
  `verilator --lint-only -Wall -f build/<dut>/<cfg>/files.f --top-module <dut>_top`.
- `--assert` is on, so bind assertions work.
- `--trace` is on, but the waveform is only written when `+DV_WAVE=<path>` is passed (`dv run --wave`).
- UVM source comes from `dv sync` (`.tools/verilator-uvm/`), sha256-checked. Do not point at another UVM.

## Code-level limits

| Limit | Why | What to write instead |
|---|---|---|
| No `uvm_hdl_*` backdoor | `+define+UVM_NO_DPI` leaves fatal stubs | frontdoor only; `dv build` adds `+define+DVSTACK_NO_HDL_BACKDOOR` and a `backdoor=1` RAL component fatals in connect_phase |
| A virtual interface cannot be compared to `null` | C++ overload ambiguity | trust the explicit handle assignment, or use the bit returned by `uvm_config_db::get` |
| `` `uvm_analysis_imp_decl(SUFFIX) `` inside a class | must be at package scope | put it in the package, before the class; the entry method is `write_<SUFFIX>` |
| A comment starting with `Verilator` | parsed as a metacomment | reword the comment |
| Parameterized class used before declaration | needs a forward declaration | `typedef class foo #(T);` first |
| `%f` in `$sscanf`/`$sformatf` for time plusargs | unsupported path | read with `%s`, then `.atoreal()` |
| `wait(<expr with a function call>)` | hangs | poll with `@(posedge clk)` / `@(negedge clk)` and a bounded counter |
| `export "DPI-C" task` consuming simulation time | `%Error-UNSUPPORTED` | the C-thread + SV polling bridge (`references/c-bridge.md`) |
| coverpoint referencing an outer class member | `%Warning-COVERIGN`, whole group ignored | `covergroup ... with function sample(args)` |
| Running the binary from `/tmp` | dyld hang / kill on this machine | run under a project directory |

## Exit and coverage plumbing

- `dv build` generates `dvstack_exit.sv` and binds it to the top: a `final` block exits according to
  `dvstack_metrics::exit_status`, skipping C++ destruction (5.050 can abort there because
  `VlProcess::t_currentp` points at a destructed process).
- `dvstack_wave.sv` is generated and bound too; it only dumps when `+DV_WAVE` is present.
- Coverage is written on all three exit paths (normal `$finish`, `$fatal` via `addExitCb`, and the
  `final`-block `_exit`), so `--cov` does not lose data on a FAIL.
- Functional coverage (covergroups) is **not** collected by Verilator; only code coverage is.
  Functional convergence is a VCS activity.

## Seeds

`dv` seeds start at 1. `+verilator+seed+0` would make Verilator pick a random seed and break
reproducibility, so the backend maps 0 to 1.

## Manuals

`src/dvstack/hdl/uvm_lib/README.md` (`本机 Verilator 限制`), `docs/design_onboarding.md` §6
(`常见报错对照`), `.agent/spike-verilator-uvm.md`, `.agent/spike-verilator-dpi-c.md`.
