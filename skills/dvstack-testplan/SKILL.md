---
name: dvstack-testplan
description: Author and maintain the DvStack testplan and regression testlists - testpoint IDs TP-<dut>-<nn>.<mm>, case names <dut>_tp<nn>_<mm>_<kind>_<idx>, covergroup names cg_<dut>_tp<nn>_<mm>, priority/method/status/configs fields, registration and traceability, dv testplan check rules, tiers and the review checklist. Use when the user asks to add a testpoint or feature, register a case, write or fix a testlist, name a covergroup, resolve an orphan case or duplicate ID error, or prepare review and signoff status.
---

# DvStack testplan and traceability

`testplan/<dut>_testplan.yaml` is the **single source of truth**. `dv testplan md` renders a derived
view for humans — never edit the rendered output. Coverage databases and the signoff gate both join
back to testpoints by name, so IDs are a contract, not decoration.

## Traceability chain

```
feature -> testpoint (TP-<dut>-<nn>.<mm>) -> case (<dut>_tp<nn>_<mm>_<kind>_<idx>)
                    |                              |
                    v                              v
           coverage (cg_<dut>_tp<nn>_<mm>)   testlist (tier/configs/seeds)
                    |                              |
                    +--------> signoff <-----------+
                     (coverage + regress + formal + review)
```

## ID contract

| Thing | Pattern | Example |
|---|---|---|
| feature id | `F<n>` | `F1` |
| testpoint id | `TP-<dut>-<nn>.<mm>` | `TP-socdemo-01.02` |
| case name / file stem | `<dut>_tp<nn>_<mm>_<kind>_<idx>` | `socdemo_tp01_02_c_01` |
| covergroup | `cg_<dut>_tp<nn>_<mm>` | `cg_socdemo_tp01_02` |
| coverpoint registration | `cg_<dut>_tp<nn>_<mm>.<coverpoint>` | `cg_refsub_tp01_01.cp_addr` |

`<dut>` is `[a-z][a-z0-9_]*`; `nn`, `mm`, `idx` are exactly two digits. `kind` is one of
`dir | rand | c | formal`, and maps to directories `directed | random | c | formal`. The `nn.mm` in
a case name must equal its testpoint's, and the case's kind must be listed in the testpoint's
`method`. Details: `references/id-contract.md`.

## Testpoint fields

| Field | Values | Notes |
|---|---|---|
| `id` | `TP-<dut>-<nn>.<mm>` | unique; the dut part must equal the plan's `dut` |
| `desc` | one sentence | unambiguous property to verify |
| `priority` | `P0` / `P1` / `P2` | P0 required for signoff, P1 important, P2 supplementary |
| `method` | subset of `dir rand c formal` | one primary method; formal only for convergent control logic |
| `cases` | list of case names | each must exist as a file and belong to this testpoint |
| `coverage` | list of covergroup/coverpoint names | must match this testpoint's `nn.mm` |
| `configs` | `all` or a list | names must exist in `tb/<dut>/configs/` |
| `status` | `draft → reviewed → passing → covered → signed` | `signed` is set by a human, never by the gate |

A testpoint with no case only warns; a testpoint with no coverage must have a scoreboard check,
otherwise review does not pass.

## Registering a new case

1. Add or pick the testpoint in `testplan/<dut>_testplan.yaml`; set `priority`, `method`, `configs`.
2. Create `tests/<dut>/<kind dir>/<case>.sv` (one class, class name == file name).
3. List the case in that testpoint's `cases:`; add any coverpoint to `coverage:`.
4. Add an entry to the right tier's testlist with `test:` and `tp:`.
5. `dv testplan check` → `dv lint` → `dv run -t <case>`; random cases need at least 3 seeds.

## What dv testplan check enforces

Errors: dut not in `dv.toml` `project.duts`; duplicate feature/testpoint id; malformed testpoint id;
dut part mismatch; priority/method/status outside the allowed sets; malformed case name; case not
belonging to its testpoint; case kind not in `method`; case file missing; coverage name not matching
the testpoint; config not present in `tb/<dut>/configs/`; unrecognized test file name; **orphan
case** (a file not registered in the plan); testlist `test` not registered; testlist `tp` unknown.
Warning: a testpoint with no case registered.

## Tiers

| Tier | Content | When | Target duration |
|---|---|---|---|
| smoke | at least one case per testpoint, seed 1 | every commit | minutes |
| nightly | all cases, several seeds each | nightly | hours |
| weekend | nightly + long random + formal | weekly | overnight |

Testlists live at `regress/testlists/<dut>_<tier>.yaml`. Schema and expansion rules:
`references/testlist.md`.

## Review and signoff

Seven review points, each with a checklist: testplan (before RTL freeze), env (after the first
end-to-end pass), code (per case), C case, formal property, coverage convergence, signoff. The
conclusion is written back as the testpoint `status`. `dv gate` requires every testpoint to be at
least `reviewed`, and checks regress/coverage/formal results — it never writes `status` back.
Checklists: `references/review.md`.

## Manuals

`docs/framework_spec.md` §12 (testplan and traceability), `docs/methodology.md` §4–§6,
`docs/testcase_guide.md` §5 (registration), `docs/review_checklist.md`,
`src/dvstack/testplan.py` (the implemented rules), `src/dvstack/templates/testplan/testplan.yaml.tmpl`.
