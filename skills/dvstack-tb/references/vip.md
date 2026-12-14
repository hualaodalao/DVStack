# Protocol VIP integration

Two VIPs ship with the framework: `vip.apb` (APB3 master) and `vip.axi` (AXI4 master for stimulus +
AXI4 slave memory model). They depend only on `uvm_pkg`, never on `dvstack_pkg`; all adaptation
happens on the tb side. Manual: `docs/vip_guide.md`. Working example: `examples/vip_minimal`.

## Load and compile order

```toml
# dv.toml
[components]
load = ["vip.apb", "vip.axi"]     # anything not listed is not registered and not compiled
```

```sh
dv sync            # writes [[component]] into dv.lock: kind="vip", version, path, filelist
dv lint            # packages provided by loaded components are allowed; unloaded ones still WARN
dv lint filelist   # design filelists and component filelists are checked together
dv build           # emits a "# component <filelist>" section into files.f
```

`files.f` order: uvm → uvm_lib → **component** → design → ral → tb → tests → tb config defines.
Because the component section precedes design and tb, `tb/<dut>/env/<dut>_pkg.sv` can simply
`import dvstack_vip_apb_pkg::*;` / `import dvstack_vip_axi_pkg::*;`.

Component filelists obey the same contract as design filelists: no absolute paths, no `..`, paths
must exist, only `+define+` / `-define` / `+incdir+` / `-v` / `-y`. Relative paths resolve against
the filelist's own directory.

A third-party VIP outside the framework is registered the same way: `kind: vip` when it ships with
a package, `kind: lib` when `dv sync` should fetch and sha256-check it.

## Instantiate in the env

```systemverilog
apb_agent        apb_agt;
axi_master_agent axi_m_agt;   // drives the DUT's AXI4 slave port
axi_slave_agent  axi_s_agt;   // answers the DUT's AXI4 master port (memory model)

virtual function void create_components();
  apb_agt = apb_agent::type_id::create("apb_agt", this);
  apb_agt.vif    = apb_vif;
  apb_agt.active = cfg.is_active;
  // ... same for axi_m_agt / axi_s_agt
endfunction
```

Handles: `mon` (monitor, always built), `sqr` and `drv` (only when active), `rsp` (AXI slave
responder). `active = 0` on the AXI agent builds **no** subcomponents at all — there is no separate
passive AXI monitor. For SoC-level passive observation write your own `dvstack_monitor_base`
subclass (`references/soc.md`).

## Adapter and expected path

When the VIP transaction type differs from the scoreboard's `T`, use
`dvstack_vip_adapter #(VIP_TXN, DV_TXN)` (an `uvm_subscriber #(VIP_TXN)`):

```systemverilog
class demo_axi_adapter extends dvstack_vip_adapter #(axi_txn, demo_axi_txn);
  `uvm_component_utils(demo_axi_adapter)
  virtual function demo_axi_txn convert(axi_txn v);
    demo_axi_txn d = demo_axi_txn::type_id::create("d");
    d.write = v.is_write; d.id = v.id; d.addr = v.addr; d.len = v.len; d.resp = v.resp;
    foreach (v.data[i]) d.data.push_back(v.data[i]);
    return d;                     // null drops this transaction
  endfunction
endclass
```

Connect in `connect_extra()` — `drv` / `rsp` are created in the agent's own `build_phase`, so they
are still null during `create_components()`:

```systemverilog
axi_master_driver d;
if (!$cast(d, axi_m_agt.drv)) `uvm_fatal("DEMO", "axi_m_agt.drv is not axi_master_driver")
d.max_outstanding = max_out;
d.ap.connect(axi_adp.analysis_export);   // VIP driver -> adapter
axi_adp.ap.connect(axi_sb.act_imp);      // adapter -> scoreboard actual side
```

Expected side: write the expectation **before** starting the item sequence.

```systemverilog
denv.axi_sb.exp_imp.write(e);
bseq.start(denv.axi_m_agt.sqr);
```

`dvstack_scoreboard_base` compares in order (expected queue, actual dequeue), so expected order must
equal completion order. With several transactions in flight a read may complete before an earlier
write; batch only adjacent same-direction transactions.

AXI slave memory helpers: `rsp.fill(addr, n_words, data)`, `rsp.read_word(addr)`, and `rsp.ap` for
observing what the DUT wrote.

## Limits

- Fixed widths: APB 32/32; AXI4 ID 4 bit, address 32 bit, data 32 bit. Changing widths means editing
  VIP source.
- No cross-ID out-of-order responses (responses are issued in acceptance order), no protocol
  checker, no sequence library.
- `WRAP` bursts and out-of-range addresses return `SLVERR` and leave memory unchanged.
- VCS-side behavior is unverified.
