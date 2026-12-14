# Hook signatures and minimal snippets

Authority: `src/dvstack/hdl/uvm_lib/README.md` and the base class sources under
`src/dvstack/hdl/uvm_lib/`. Never override a phase method; implement these instead.

## Signatures

```systemverilog
virtual function void apply_cfg();                          // cfg: read +DV_PA_<KEY> here
virtual function dvstack_cfg_base create_cfg();             // test: return <dut>_cfg
virtual function void set_config();                         // test: after load(), before build_env()
virtual function void build_env();                          // test: create env, assign to env
virtual task run_test_sequence(uvm_phase phase);            // test: called after reset release
virtual function void create_components();                  // env
virtual function void connect_extra();                      // env
virtual task body();                                        // sequence: env/cfg already filled
virtual function dvstack_monitor_base #(REQ) create_monitor();          // agent
virtual function dvstack_sequencer #(REQ, RSP) create_sequencer();      // agent
virtual function dvstack_driver_base #(REQ, RSP) create_driver();       // agent
virtual task drive_item(REQ item);                          // driver
virtual task observe(output T t);                           // monitor: null = no transaction
virtual function void build_extra();                        // driver/monitor: build-time init
virtual function bit compare(T expected, T actual);         // scoreboard
virtual function bit check(T t);                            // checker: 0 records a mismatch
virtual function string item_str(T t);                      // scoreboard / checker
virtual function void sample(T t);                          // coverage
virtual function DV_TXN convert(VIP_TXN v);                 // vip adapter: null drops it
virtual task wait_ready();                                  // C bridge
virtual task wait_tick();                                   // C bridge
virtual task c_write32(int unsigned addr, int unsigned data);           // C bridge
virtual task c_read32(int unsigned addr, output int unsigned data);     // C bridge
virtual function uvm_reg_block create_model();              // RAL
virtual function uvm_reg_adapter create_adapter();          // RAL
virtual function uvm_sequencer_base get_sequencer();        // RAL
virtual function string get_hdl_path_root();                // RAL: backdoor only
virtual function void apply_mapping();                      // RAL
virtual function BUS_TXN create_txn(const ref uvm_reg_bus_op rw);       // reg adapter
virtual function void fill_op(BUS_TXN txn, ref uvm_reg_bus_op rw);      // reg adapter
```

## cfg

```systemverilog
class demo_cfg extends dvstack_cfg_base;
  int unsigned wait_cycles = 200000;
  `uvm_object_utils(demo_cfg)
  function new(string name = "demo_cfg"); super.new(name); endfunction
  virtual function void apply_cfg();
    void'(dvstack_plusargs::get_cfg_int("WAIT_CYCLES", wait_cycles));
  endfunction
endclass
```

`is_active`, `drain_time_ns`, `wait_rst`, `seed` are base fields; set them in `set_config()`.

## env

```systemverilog
virtual function void create_components();
  agt = demo_agent::type_id::create("agt", this);
  agt.vif = vif;                       // explicit handle, no config_db below top
  sb  = demo_scoreboard::type_id::create("sb", this);
endfunction

virtual function void connect_extra();
  agt.mon.ap.connect(sb.act_imp);      // connections go here, not in create_components
endfunction
```

`create_components()` runs before children's build phases: handles to `drv` / `rsp` are still null
there. Anything that touches them belongs in `connect_extra()`.

## agent, driver, monitor

```systemverilog
class demo_agent extends dvstack_agent_base #(demo_txn, demo_txn);
  virtual demo_if vif;
  virtual function dvstack_monitor_base #(demo_txn) create_monitor();
    demo_monitor m = demo_monitor::type_id::create("mon", this);
    m.vif = vif;
    return m;
  endfunction
endclass

virtual task drive_item(demo_txn item);
  @(negedge vif.clk);
  vif.valid <= 1'b1; vif.addr <= item.addr; vif.wdata <= item.data;
  @(posedge vif.clk);
  item.rdata = vif.rdata;              // RAL needs the response written back into req
  @(negedge vif.clk); vif.valid <= 1'b0;
endtask

virtual task observe(output demo_txn t);
  t = null;
  @(posedge vif.clk);
  if (vif.valid === 1'b1 && vif.ready === 1'b1) begin
    t = demo_txn::type_id::create("t");
    t.addr = vif.addr; t.data = vif.wdata;
  end
endtask
```

A monitor must be created by a `dvstack_agent_base #(T,T)` (its `build_phase` casts the parent), and
the agent inside `dvstack_base_env::create_components()`. It runs in active and passive mode alike.

## scoreboard vs checker

- `dvstack_scoreboard_base #(T)`: in-order expected queue. Write `sb.exp_imp.write(e)` **before**
  starting the item sequence; expected order must equal completion order, so with several
  transactions in flight batch only adjacent same-direction ones.
- `dvstack_checker_base #(T)`: act-only, no expected queue. Use it when expectations are derived
  from observations (SoC level). `check(t)` returns 0 to record a mismatch.

```systemverilog
virtual function bit compare(demo_txn exp, demo_txn act);
  return exp.addr == act.addr && exp.data == act.data;
endfunction
```

A checker model must keep advancing after a failure: record the first reason, then update shadows
according to what the DUT actually did. Returning early desynchronizes the model and every later
observation cascades into unrelated errors.

## coverage

`dvstack_coverage_base #(T)` is a `uvm_subscriber`: its `write(t)` calls your `sample(t)`. Declare
the covergroup in the subclass, construct it in `new()`, and sample it with explicit arguments.

```systemverilog
class demo_cov extends dvstack_coverage_base #(demo_txn);
  // A coverpoint may only reference sample arguments or module-level signals. Referencing an
  // outer class member makes 5.050 ignore the whole group (%Warning-COVERIGN).
  covergroup cg_demo_tp01_01 with function sample(bit [7:0] addr, bit slverr);
    option.per_instance = 1;
    cp_addr:   coverpoint addr   { bins low = {[0:3]}; bins high = {[4:15]}; }
    cp_slverr: coverpoint slverr { bins ok = {1'b0}; bins err = {1'b1}; }
  endgroup
  `uvm_component_utils(demo_cov)
  function new(string name = "cov", uvm_component parent = null);
    super.new(name, parent);
    cg_demo_tp01_01 = new();
  endfunction
  virtual function void sample(demo_txn t);
    cg_demo_tp01_01.sample(t.addr, t.slverr);
  endfunction
endclass
```

Register `cg_demo_tp01_01.cp_addr` in the testpoint's `coverage:` list; functional coverage is a VCS
activity. Working pattern: `examples/ref_subsystem/tb/refsub/env/refsub_pkg.sv` (`refsub_apb_coverage`).
