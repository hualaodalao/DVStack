---
name: dvstack-tb
description: Write or modify SystemVerilog testbench and testcases in a DvStack user repo - the hook-only dvstack UVM skeleton (base_test, base_env, base_sequence, agent, driver, monitor, scoreboard, checker, coverage), Verilator 5.050 limits, and VIP / register-model / C-bridge / SoC passive-observation integration. Use when the user asks to add a testcase, build an env or agent, write a driver or monitor, connect a scoreboard, load an APB/AXI VIP, attach a UVM register model, write a C-driven case, or fix a dv lint error in tb code.
---

# DvStack tb and cases

The framework fixes the flow; user code only implements hooks. Phase methods, reset handling,
objections, reseed, the `DV_RESULT` line and the FAIL exit path all live in the base classes.

## Iron rules

1. Inherit the matching base: test → `dvstack_base_test`, env → `dvstack_base_env`, virtual
   sequence → `dvstack_base_sequence`, agent → `dvstack_agent_base #(REQ,RSP)`, driver →
   `dvstack_driver_base #(REQ,RSP)`, monitor → `dvstack_monitor_base #(T)`, scoreboard →
   `dvstack_scoreboard_base #(T)`, act-only checker → `dvstack_checker_base #(T)`, coverage →
   `dvstack_coverage_base #(T)`.
2. **Never override a phase method** (`build_phase`, `connect_phase`, `run_phase`, `report_phase`,
   ...). Implement the hook instead. `dv lint` errors on this; formal cases are exempt.
3. No `run_test()` outside `tb/<dut>/top/<dut>_top.sv`; no `$finish`, `$fatal`,
   `$value$plusargs`, `$test$plusargs` in user code.
4. No plusarg or macro literals in tb. Parameters arrive through the cfg object: the tb config's
   `plusargs:` map is passed as `+DV_PA_<KEY>` and read in `apply_cfg()` via
   `dvstack_plusargs::get_cfg_int/str("KEY", v)`.
5. Start sequences on `env.vseqr`. Active/passive is decided by `cfg.is_active`, not by a local flag.
6. Pass cfg and vif by **explicit handle** (`env.cfg = cfg`, `agt.vif = vif`). `uvm_config_db` is
   only for top → test vif distribution, scope exactly `"uvm_test_top"`, exact key, no wildcard.
7. One class per case file under `tests/<dut>/{directed,random,c}/`, class name == file name, name
   pattern `<dut>_tp<nn>_<mm>_<kind>_<idx>`.
8. Every case needs a self-checking path: scoreboard comparison, checker, or explicit checks.
9. Covergroups are named `cg_<dut>_tp<nn>_<mm>` and registered in the testpoint's `coverage:` list.
   Functional coverage is collected on VCS only; Verilator does not collect it.

Rules 2–6 and 7 are machine-checked (`dv lint`, `dv testplan check`); the base-class inheritance of
env/agent/etc. and the covergroup naming in SV are conventions — see the enforcement table in
`skills/README.md`.

## Hook map

| Base | Fixed by the base | You implement |
|---|---|---|
| `dvstack_cfg_base` | reads `+DV_TEST/+DV_CFG/+DV_SEED`; `is_active`, `drain_time_ns`, `wait_rst` | fields + `apply_cfg()` |
| `dvstack_base_test` | build/run/report flow, reset wait, reseed, `DV_RESULT` + yaml, `$fatal(1)` on FAIL | `create_cfg()` `set_config()` `build_env()` `run_test_sequence(phase)` |
| `dvstack_base_env` | creates `vseqr`, holds `cfg` | `create_components()` `connect_extra()` |
| `dvstack_base_sequence` | `pre_start()` fills `env` / `cfg` | `body()` |
| `dvstack_agent_base #(REQ,RSP)` | active/passive decides sqr/drv creation; connects `seq_item_port` | `create_monitor()` `create_sequencer()` `create_driver()` |
| `dvstack_driver_base #(REQ,RSP)` | `get_next_item` → `item_done` loop | `drive_item(REQ)` `build_extra()` |
| `dvstack_monitor_base #(T)` | `forever observe(t)` → `ap.write(t)` when non-null | `observe(output T t)` `build_extra()` |
| `dvstack_scoreboard_base #(T)` | `exp_imp`/`act_imp`, expected queue, in-order compare, mismatch count | `compare(exp, act)` `item_str(T)` |
| `dvstack_checker_base #(T)` | act-only: `act_imp` → `check()`, mismatch count, report line | `check(T)` `item_str(T)` |
| `dvstack_coverage_base #(T)` | `uvm_subscriber` interface | `sample(T)` |
| `dvstack_vip_adapter #(VIP_TXN,DV_TXN)` | third-party txn → `ap` | `convert(VIP_TXN)` (null = drop) |
| `dvstack_c_bridge_base` | C thread polling, objections, `c_status` | `wait_ready()` `wait_tick()` `c_write32()` `c_read32()` |
| `dvstack_ral_base` | model/adapter build, `lock_model`, `reset`, `set_sequencer`, `set_auto_predict(1)` | `create_model()` `create_adapter()` `get_sequencer()` `get_hdl_path_root()` `apply_mapping()` |
| `dvstack_reg_adapter_base #(BUS_TXN)` | `provides_responses=0`, `reg2bus`/`bus2reg` | `create_txn(rw)` `fill_op(txn, rw)` |

Signatures and minimal snippets: `references/hooks.md`.

## Case skeleton (dir / rand)

```systemverilog
import uvm_pkg::*;
`include "uvm_macros.svh"
import dvstack_pkg::*;
import <dut>_pkg::*;

class <dut>_tp01_01_rand_01 extends dvstack_base_test;
  `uvm_component_utils(<dut>_tp01_01_rand_01)

  function new(string name = "<dut>_tp01_01_rand_01", uvm_component parent = null);
    super.new(name, parent);
  endfunction

  virtual function dvstack_cfg_base create_cfg();
    return <dut>_cfg::type_id::create("cfg");
  endfunction

  virtual function void build_env();
    <dut>_env denv;
    virtual <dut>_if vif;
    if (!uvm_config_db #(virtual <dut>_if)::get(this, "", "vif", vif))
      `uvm_fatal("TB", "no vif")
    denv = <dut>_env::type_id::create("env", this);
    denv.vif = vif;
    env = denv;
  endfunction

  virtual task run_test_sequence(uvm_phase phase);
    my_vseq seq = my_vseq::type_id::create("seq");
    seq.start(env.vseqr);
  endtask
endclass
```

`set_config()` is the place to override cfg fields after `cfg.load()` and before `build_env()`
(e.g. `cfg.is_active = 0` for a C-driven case).

## Verilator 5.050 limits (must obey in code)

- `+define+UVM_NO_DPI` is fixed: no `uvm_hdl_*` backdoor; DPI-C paths are VCS-only.
- A virtual interface cannot be compared to `null` (C++ ambiguity). Trust the explicit assignment
  or use the return value of `uvm_config_db::get`.
- `` `uvm_analysis_imp_decl(SUFFIX) `` must be at **package scope**, never inside a class; the
  generated method is `write_<SUFFIX>`.
- Comments must not start with `Verilator` (parsed as a metacomment).
- Parameterized classes used before declaration need a `typedef class` forward declaration.
- No `%f`: read time plusargs with `%s` then `.atoreal()`.
- `wait(<expr containing a function call>)` hangs; use `@(posedge/negedge clk)` loops.
- Run Verilator binaries under a project directory, not `/tmp`.

Details and workarounds: `references/verilator.md`.

## Integration

| Topic | Reference |
|---|---|
| Load `vip.apb` / `vip.axi`, adapter, expected path, limits | `references/vip.md` |
| External-generated UVM register model, adapter, backdoor contract | `references/ral.md` |
| C-driven case: platform API, bridge hooks, `_shared`, C1–C7, verdict | `references/c-bridge.md` |
| SoC level: software stimulus + passive observation + joint checker | `references/soc.md` |

## Copy from a working example

| Example | Shows |
|---|---|
| `examples/minimal` | smallest runnable skeleton, dir/rand/c/formal cases, coverage, gate |
| `examples/vip_minimal` | APB3 master + AXI4 master + AXI4 slave VIP roles on one DUT |
| `examples/ref_subsystem` | APB3 config + AXI4 data, outstanding / multi-ID / out-of-order, RAL, C golden, formal, coverage, gate |
| `examples/soc_minimal` | C-driven stimulus, all-passive observation, one joint checker, negative write-conflict case |

## Manuals

`src/dvstack/hdl/uvm_lib/README.md` (authoritative hook table), `docs/testcase_guide.md`,
`docs/framework_spec.md` §6, `docs/vip_guide.md`, `docs/ral_guide.md`, `docs/c_case_guide.md`,
`docs/soc_guide.md`, `docs/reuse_guide.md`.
