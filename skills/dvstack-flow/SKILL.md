---
name: dvstack-flow
description: Run the DvStack verification flow in a user repo that has dv.toml - dv init, sync, lint, build, run, wave, formal, regress, coverage, gate, testplan - with artifact locations, exit codes and tool/config/compile-time error handling. Use when the user asks to build, run a testcase, run a regression, collect coverage, run formal properties, open a waveform, or pass the signoff gate in a DvStack project. For root-causing a simulation FAIL use dvstack-debug instead.
---

# DvStack flow

DvStack separates the framework (a pip wheel providing `dv`, the UVM skeleton, VIPs and templates)
from the user repo (RTL registration, tb, cases, testplan, testlists). This skill is the command
surface for the user repo.

## When to use

Use it for anything that runs `dv`, or that fails before/during compilation: missing toolchain,
`dv sync` not run, lint errors, filelist contract violations, define conflicts, missing artifacts.

Do **not** use it to root-cause a simulation that ran and reported FAIL — that is `dvstack-debug`.
Writing tb/cases is `dvstack-tb`; testplan/testlist authoring is `dvstack-testplan`.

## Preconditions

1. `dv` comes from the framework install (a venv). Check with `dv --version`.
2. Tool versions are declared in the framework's `toolchain.yaml`; `dv` warns on mismatch and
   errors with the global `--strict` flag. Do not edit `toolchain.yaml` from a user repo.
3. `dv sync` must have run before `dv build`: it fetches UVM source, components and design repos
   and writes `dv.lock`. `kind: vip` components ship with the framework and are only registered.
4. `dv.toml` `[project] sim` selects the backend. Verilator is the verified local backend; the VCS
   backend is implemented but **unverified**, and `dv coverage` only supports Verilator.
5. Run commands from the user repo root. Verilator binaries must run under a project directory,
   not `/tmp`.

## Command map

| Command | What it does | Key flags |
|---|---|---|
| `dv init <path> --dut <dut>` | Create a user repo from the project template | `--project` |
| `dv sync` | Fetch UVM / components / designs, write `dv.lock` | — |
| `dv lint [structure\|filelist]` | Structural checks on tb/tests (default) or design+component filelists | `--dut` |
| `dv build` | lint, merge filelists, compile | `--dut --config --cov` |
| `dv run` | build then run one case | `-t --dut --config --seed --wave --cov --timeout --build-only` |
| `dv wave` | Open a waveform in a viewer (for humans) | `-t --dut --config --seed --run-dir --file` |
| `dv formal` | Run formal cases with sby | `-t --dut --config --mode {bmc,prove,cover} --depth --engine {smtbmc,pdr} --multiclock --jobs --timeout --list` |
| `dv regress` | Expand a testlist, run in parallel, triage | `-l --dut --tag --exclude-tag --jobs --retries --retry-all --seed-base --timeout --wave --wave-on-fail --only-failed --list --junit --all --cov` |
| `dv coverage` | Merge dat, check thresholds and testplan gaps | `--dut --config --run-id --dat --all-configs --annotate --list` |
| `dv gate` | Signoff gate over existing regress/coverage/formal/review results | `--dut --tier {smoke,nightly,weekend} --regress --formal --coverage --list` |
| `dv testplan {check,md}` | Validate the testplan, or render a derived markdown view | — |

Full options and artifacts: `references/commands.md`.

## Typical chains

```sh
# first time in a fresh user repo
dv sync
dv lint && dv lint filelist
dv testplan check
dv build --dut <dut> --config cfg_default
dv run -t <dut>_tp01_01_dir_01 --config cfg_default --seed 1

# regression, then convergence, then signoff
dv regress -l regress/testlists/<dut>_smoke.yaml --jobs 4
dv regress -l regress/testlists/<dut>_nightly.yaml --cov --jobs 8
dv coverage --dut <dut> --config cfg_default
dv formal --dut <dut> --config cfg_default
dv gate --dut <dut> --tier nightly

# re-run only what failed, with waveforms
dv regress --only-failed <run_id> --wave-on-fail
```

`dv gate` never re-runs anything: it reads existing artifacts and judges. Missing data source is a
FAIL, not a skip.

## Artifacts

| Path | Written by |
|---|---|
| `dv.lock` | `dv sync` |
| `build/<dut>/<cfg>/files.f`, `build.log`, `obj_dir/`, `.build_stamp`, `dvstack_wave.sv`, `dvstack_exit.sv` | `dv build` |
| `regress/results/runs/<dut>/<cfg>/<test>_s<seed>/{sim.log,result.yaml}` | `dv run` |
| `regress/results/<run_id>/{summary.json,report.md,runs/<dut>/<cfg>/<job>/}` | `dv regress` |
| `coverage/results/<run_id>/{summary.json,report.md,merged.dat,scoped.dat,coverage.info}` | `dv coverage` |
| `formal/results/<run_id>/{summary.json,report.md,<dut>/<cfg>/<case>/}` | `dv formal` |
| `signoff/results/<dut>_gate_<date>_<hash6>/{summary.json,report.md}` | `dv gate` |
| `regress/results/history.jsonl`, `formal/results/history.jsonl`, `signoff/results/history.jsonl` | append-only run history |
| testplan markdown | `dv testplan md` prints to stdout; `--out <path>` writes a file (derived, never edit) |

`run_id` is `<dut>_<tier>_<YYYYMMDD>_<hash6>`; a re-run of the same id gets an `_r2`, `_r3` suffix.
Every `summary.json` is the machine-readable verdict; `report.md` is the human view.

## Verdicts and exit codes

- A run's `kind` comes from the `DV_RESULT: TEST=… CONFIG=… SEED=… STATUS=PASS|FAIL` line in
  `sim.log`: `timeout` (killed by `--timeout`), `crash` (no DV_RESULT line), `pass` (STATUS=PASS and
  rc 0), otherwise `fail`. A C case that reports PASS but whose `c_status` is not 1 is downgraded to
  `fail` with reason `c case did not report DV_STATUS_PASS`. `result.yaml` carries
  `compared / mismatches / uvm_errors / c_status`.
- In a regression, `verdict = ok` when `kind == job.expect`, else `bad`. A negative case declared
  `expect: fail` is therefore an **ok** job when it fails; `report.md` lists those separately.
- `dv run` / `dv regress` / `dv formal` / `dv coverage` / `dv gate` exit non-zero on FAIL; CI can
  block on the exit code alone.
- `dv lint` errors block `dv build`. Warnings do not.

## Errors before the simulation runs

See `references/troubleshooting.md`. The frequent ones:

- `--config required` — several yaml files in `tb/<dut>/configs/`; pass `--config` explicitly.
- `define X: tb config has …, design … has …` — same define with different values; unify.
- `option not allowed in design filelist` — `-f` / `-G` / `-pvalue` belong in tb config `params:`.
- `没有带 coverage 的 regress run` — run `dv regress --cov` first, or pass `--dat`.
- `<backend> 后端未实现覆盖率收敛` — `dv coverage` supports Verilator only.

## References

- `references/commands.md` — per-command options, defaults and artifacts.
- `references/troubleshooting.md` — tool / config / compile / artifact errors and their fixes.
- Manuals: `docs/framework_spec.md` §9 (command table), `docs/methodology.md` §8 (a full flow),
  `docs/coverage_guide.md`, `docs/formal_guide.md`, `docs/gate_guide.md`, `docs/design_onboarding.md`.
