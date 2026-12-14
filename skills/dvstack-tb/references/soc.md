# SoC level: software stimulus + passive observation

Manual: `docs/soc_guide.md`. Working example: `examples/soc_minimal` (APB3 config port, dual-master
SRAM, descriptor-chain DMA, IRQ output).

## Three conventions

| Convention | How | Why |
|---|---|---|
| No CPU model | software = a self-checking C test reaching MMIO through `dvstack_c_bridge_base`'s `c_write32` / `c_read32` | a real core plus lockstep needs an external toolchain, outside the framework boundary |
| Interrupts by polling | C polls `STATUS` / `IRQ_PEND`; the SV IRQ monitor only counts and compares | the platform API has no event channel; polling behaves the same on silicon |
| Everything passive | `cfg.is_active = 0`; the config port uses `vip.apb`'s passive agent, other paths use tb-written observation agents | stimulus has exactly one source (software), so observation stays decoupled from it |

Observation points are **DUT top-level output ports** — no bind, no hierarchical references
(Verilator-friendly, and easy to swap implementations).

## Observation agents

Skeleton constraints: an observation agent must extend `dvstack_agent_base #(T,T)` because
`dvstack_monitor_base #(T)`'s `build_phase` casts its parent to that type; the agent must be created
inside `dvstack_base_env::create_components()` (parent must be the env with a non-null `cfg`,
otherwise fatal).

```systemverilog
class socdemo_mem_monitor extends dvstack_monitor_base #(socdemo_obs);
  virtual socdemo_mem_if vif;      // assigned by the agent in create_monitor()
  bit master;                      // which port this is

  virtual task observe(output socdemo_obs t);
    t = null;
    @(posedge vif.clk);
    if (vif.valid === 1'b1 && vif.ready === 1'b1) begin
      t        = socdemo_obs::type_id::create("t");
      t.kind   = socdemo_obs::OBS_MEM;
      t.master = master;
      t.write  = vif.we;
      t.addr   = {22'b0, vif.addr};
      t.t      = $realtime;
    end
  endtask
endclass
```

One unified observation transaction with a `kind` field (e.g. `OBS_APB` / `OBS_MEM` / `OBS_IRQ`) lets
a single checker see every path in time order. Convert third-party VIP transactions with
`dvstack_vip_adapter` (`references/vip.md`).

## Joint checker: `dvstack_checker_base`

`dvstack_scoreboard_base` is an in-order expected queue; passive observation has no sequence writing
expectations (empty `exp_q` → `NO_EXP` mismatches). So the SoC level uses the act-only
`dvstack_checker_base #(T)`: each observation calls `check(t)`, returning 0 records a mismatch in
`dvstack_metrics` and reports a `uvm_error`.

Expectations are derived from observations: shadow registers + shadow memory + a descriptor-chain
state machine + an IRQ count.

Two implementation rules that decide whether this works:

1. **The model always advances with the DUT.** After a failing observation, do not return early and
   skip the state update — the model desynchronizes and every later observation cascades into
   unrelated errors. Record the first failure reason, then keep updating shadows according to what
   the DUT actually did (e.g. apply a write only when the DUT accepted it, `t.write && !t.slverr`).
2. **End-of-test consistency is called by the case.** tb may not override `report_phase`, so the
   checker exposes `final_check()` and the case calls it after the C thread reports `c_status`:

```systemverilog
virtual task run_test_sequence(uvm_phase phase);
  while (dvstack_metrics::c_status == dvstack_metrics::C_STATUS_NONE)
    @(posedge denv.cr_vif.clk);          // bounded by cfg.wait_cycles in the real case
  repeat (4) @(posedge denv.cr_vif.clk); // let the last observations reach the checker
  denv.chk.final_check();
endtask
```

## Volatile status visibility

DMA events and W1C writes become visible to the outside on the **next** cycle. Only changes whose
time is strictly earlier than the observation time may participate in the expectation
(`pend_t < t`), otherwise same-cycle sampling is ambiguous.

## Multi-master consistency

One shadow memory plus a per-port write record. A word written by both masters is a conflict:
`w_cpu[a]` / `w_dma[a]`. The negative case in `examples/soc_minimal`
(`socdemo_tp02_02_c_01`) expects exactly those conflicts and FAILs with exit code 1 — that is a
passing negative test, not a broken environment.

## Reference results

`examples/soc_minimal`: three positive cases PASS (compared 117 / 73 / 175, mismatches 0), the
negative case FAILs with 8 write-conflict mismatches and no cascade, smoke regression 3/3 ok.
