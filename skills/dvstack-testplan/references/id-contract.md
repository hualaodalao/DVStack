# ID contract

Implemented in `src/dvstack/testplan.py`; these are the exact patterns.

```python
TP_RE   = r"^TP-(?P<dut>[a-z][a-z0-9_]*)-(?P<nn>\d{2})\.(?P<mm>\d{2})$"
CASE_RE = r"^(?P<dut>[a-z][a-z0-9_]*)_tp(?P<nn>\d{2})_(?P<mm>\d{2})_(?P<kind>dir|rand|c|formal)_(?P<idx>\d{2})$"
CG_RE   = r"^cg_(?P<dut>[a-z][a-z0-9_]*)_tp(?P<nn>\d{2})_(?P<mm>\d{2})(\.\w+)?$"
KIND_DIR = {"dir": "directed", "rand": "random", "c": "c", "formal": "formal"}
PRIORITIES = ("P0", "P1", "P2")
METHODS    = ("dir", "rand", "c", "formal")
STATUSES   = ("draft", "reviewed", "passing", "covered", "signed")
```

## What must agree

- The plan's `dut` must be in `dv.toml` `[project] duts`, and every testpoint's dut part must equal it.
- A case's `nn.mm` must equal its testpoint's `nn.mm`; its `dut` must match too.
- A case's `kind` must be in the testpoint's `method`, and the file must live in
  `tests/<dut>/<KIND_DIR[kind]>/<case>.sv`.
- A coverage entry must be `cg_<dut>_tp<nn>_<mm>` optionally followed by `.<coverpoint>`, with the
  same `nn.mm` as the testpoint.
- `configs: all` means every yaml in `tb/<dut>/configs/`; a list must name existing ones.
- Feature ids and testpoint ids must be unique within the plan.
- Every test file under `tests/<dut>/{directed,random,c,formal}/` must be registered somewhere —
  an unregistered file is an **orphan case** error, and a file whose name does not match `CASE_RE`
  is an "unrecognized test file" error.

## Worked example

```yaml
dut: socdemo
version: 0.1
features:
  - id: F1
    name: software-driven DMA
    desc: CPU programs descriptors over APB and the DMA moves data.
    testpoints:
      - id: TP-socdemo-01.01
        desc: a two-descriptor chain moves both blocks correctly
        priority: P0
        method: [c]
        cases: [socdemo_tp01_01_c_01]
        coverage: []
        configs: all
        status: passing
```

In a user repo the case file is `tests/<dut>/c/<case>.sv` with class `<case>`; a C case also needs
`c_cases/<dut>/selftest/<case>/<case>.c` with entry `int <case>_main(void)`. Real example:
`examples/soc_minimal/tests/socdemo/c/socdemo_tp01_01_c_01.sv`.

## Frequent errors

| Message | Fix |
|---|---|
| `bad testpoint id '...' (expect TP-<dut>-<nn>.<mm>)` | two-digit `nn` and `mm`, a dot between them, lowercase dut |
| `bad case name '...'` | `<dut>_tp<nn>_<mm>_<kind>_<idx>`, kind in `dir/rand/c/formal`, two-digit idx |
| `case '...' does not belong to this testpoint` | the `nn.mm` in the case name differs from the testpoint's |
| `case '...' kind 'c' not in method ['dir']` | add the kind to `method`, or move the case |
| `case file missing tests/...` | create the file, or remove the registration |
| `coverage '...' must be cg_<dut>_tp<nn>_<mm>[.<coverpoint>]` | rename the covergroup or fix the registration |
| `config '...' not in tb/<dut>/configs/` | add the config yaml or correct the name |
| `orphan case ... not registered` | register it under the right testpoint |
| `unrecognized test file ...` | rename the file to the case pattern |
| `duplicate testpoint id ...` | ids are unique per plan |
| `<testlist>: test '...' not registered` | register the case in the plan first |
| `<testlist>: tp '...' not in ...` | the testlist's `tp` must exist in the plan |

A testpoint with `cases: []` only warns — useful while a plan is being written, but the signoff gate
requires P0/P1 testpoints to have a passing job.
