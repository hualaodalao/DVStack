# From a name in a log to a file in the repo

## Where the source is

| What | Where |
|---|---|
| Merged compile list (absolute paths, fixed order) | `build/<dut>/<cfg>/files.f` |
| Fetched design repos | `.dv/designs/<name>/` (written by `dv sync`) |
| Local design registered in `dv.toml` | the `path` of that `[[design]]` entry, e.g. `design/` |
| A design's own filelist | `<design path>/filelists/<name>.dv.f` |
| Fetched `kind: lib` components | `.dv/components/` |
| Framework-shipped VIPs | inside the installed wheel, `src/dvstack/hdl/vip/{apb,axi}` in this repo |
| UVM source | `.tools/verilator-uvm/src` (Verilator, sha256-checked by `dv sync`) |
| tb | `tb/<dut>/{top,wrappers,configs,agents,env}` |
| cases | `tests/<dut>/{directed,random,c,formal}` |
| C code | `c_cases/<dut>/{common,golden,selftest}` and `c_cases/_shared/` |
| generated formal harness | `build/<dut>/<cfg>/formal/<case>/harness.sv` |

`files.f` section order: uvm → uvm_lib → `# component <filelist>` → design → ral → `<dut>_tb.f` →
tests → wave bind → exit bind (Verilator only). Reading it top to bottom tells you which file
provides a module and which include directories are in scope.

## Mapping a hierarchical name

A waveform/log name like `top.u_wrap.u_dut.u_fifo.wr_ptr` is a chain of **instance** names:

1. `top` — the testbench top, `tb/<dut>/top/<dut>_top.sv`.
2. `u_wrap` — the wrapper instance, `tb/<dut>/wrappers/<dut>_wrap.sv`. The wrapper only maps flat
   DUT ports to `<dut>_if`; no `always`/`initial`, no classes, no plusargs.
3. `u_dut` — the DUT instance inside the wrapper; its module name is the design top. Find that
   module in the design's filelist, then in `.dv/designs/<name>/` or the local design path.
4. deeper instances — RTL internal hierarchy.

```sh
grep -n "u_dut\|u_wrap" tb/<dut>/wrappers/<dut>_wrap.sv tb/<dut>/top/<dut>_top.sv
grep -rn "module <name>" .dv/designs/<name>/ design/
```

A UVM path (`uvm_test_top.env.agt.mon`) is a **component** path, not RTL: it maps to tb classes in
`tb/<dut>/env/<dut>_pkg.sv` and the agent classes. `uvm_test_top` is the test instance created by
`run_test()` in the top.

Assertions are attached without touching design source: `tb/<dut>/top/<dut>_sva_bind.sv` binds to
the DUT module. The tb filelist order is `<dut>_if.sv` → `<dut>_wrap.sv` → `<dut>_pkg.sv` →
`<dut>_top.sv`, with the bind appended last.

## Parameter and define chain

`<dut>_top` parameter → wrapper → DUT. tb config `params:` overrides the top parameter via `-G`
(Verilator) or `-pvalue+` (VCS). If a config value seems ignored, check that the top actually
declares a parameter of that name and that the wrapper forwards it instead of hardcoding a value.
A define present in both tb config and the design filelist with different values is a build error.

## When the compile is silent about a real problem

`dv build` uses `-Wno-lint -Wno-fatal`, so an unconnected DUT port can pass. Cross-check:

```sh
verilator --lint-only -Wall -f build/<dut>/<cfg>/files.f --top-module <dut>_top
```

Immediate assertions work on Verilator (`dv build` adds `--assert`) and VCS; concurrent SVA and
covergroups are VCS-only.

## Formal

A counterexample trace is `formal/results/<run_id>/<dut>/<cfg>/<case>/engine_*/trace*.vcd`. Signal
names in it are the harness's, generated from the property's port list; the harness itself is
`build/<dut>/<cfg>/formal/<case>/harness.sv`. A white-box probe reported as "no driver" is a
framework bug — report it together with that harness file.

## Manuals

`docs/design_onboarding.md` (design contract, wrapper steps, §6 `常见报错对照`),
`src/dvstack/hdl/rtl_wrap/README.md`, `docs/framework_spec.md` §4.3 and §7.
