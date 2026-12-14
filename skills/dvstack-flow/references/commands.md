# Command reference

Source: `dv <cmd> --help` and `src/dvstack/cli.py`. Defaults below are the implemented ones.
Chinese manuals: `docs/framework_spec.md` §9 (`命令表`), `docs/methodology.md` §8
(`一次完整的验证流程`).

## Global

`dv [--version] [--strict] <cmd>` — `--strict` turns a toolchain version mismatch into an error
instead of a warning.

## init

`dv init <path> --dut <dut> [--project <name>]` — `<path>` must not already contain `dv.toml`.
Creates `tb/<dut>/{top,wrappers,configs,agents,env}` plus a `tb/soc/` skeleton,
`tests/<dut>/{directed,random,c,formal}/`, `c_cases/<dut>/{common,golden,selftest}/`, `formal/`,
`coverage/`, `signoff/`, `testplan/`, `regress/testlists/`, `build/`, `.dv/`, and the files
`dv.toml`, `Makefile`, `.gitignore`, `.agent/CONTEXT.md`, `tb/<dut>/configs/cfg_example.yaml`,
`testplan/<dut>_testplan.yaml`, `regress/testlists/<dut>_smoke.yaml`, one random case skeleton, and
the tb interface / package / top / filelist templates. Layout source:
`src/dvstack/templates/project/layout.yaml`.

## sync

`dv sync` — reads `dv.toml`, fetches UVM source, `kind: lib` components (sha256 checked) and design
repos into `.dv/`, registers `kind: vip` components that ship with the framework, writes `dv.lock`.
Run it after any change to `dv.toml` `[components]` or `[[design]]`.

## lint

`dv lint [structure|filelist] [--dut <dut>]`
- `structure` (default): checks `tb/<dut>/**` and `tests/<dut>/**` plus `c_cases/`. Errors block
  `dv build`.
- `filelist`: checks each design's `filelists/<name>.dv.f` and each loaded component's filelist
  against the design contract (allowed options, relative existing paths).

## build

`dv build [--dut] [--config] [--cov]` — lint, merge filelists into
`build/<dut>/<cfg>/files.f`, compile. Order is fixed:
uvm_pkg → uvm_lib → components → design → ral → `<dut>_tb.f` → tests → wave bind → exit bind
(Verilator only). `--cov` builds the coverage variant. `--config` is required when
`tb/<dut>/configs/` holds more than one yaml.

## run

`dv run [-t <test>] [--dut] [--config] [--seed] [--wave] [--cov] [--timeout <s>] [--build-only]`
- default timeout 600 s; default seed 1.
- writes `regress/results/runs/<dut>/<cfg>/<test>_s<seed>/{sim.log,result.yaml}`.
- `--wave` adds `trace.vcd` (Verilator) or `trace.fsdb` (VCS, unverified) to that directory.
- `--build-only` compiles without running.

## wave

`dv wave [-t --dut --config --seed | --run-dir <dir> | --file <wave>]`
- resolves the viewer from `toolchain.yaml` `waveform` (Verilator → surfer, VCS → verdi) and starts
  it with the waveform's directory as cwd.
- `--run-dir` opens a regression job's waveform; `--file` opens any waveform, e.g. a formal
  counterexample trace.
- This is a **GUI for humans**. Agents parse waveforms with `dvstack-debug`'s probe instead.

## formal

`dv formal [-t <case>]... [--dut] [--config] [--mode {bmc,prove,cover}] [--depth <n>]
[--engine {smtbmc,pdr}] [--multiclock] [--jobs <n>] [--timeout <s>] [--list]`
- cases come from `testplan` entries whose `method` includes `formal`, configured by
  `formal/<dut>.yaml`; `-t` overrides the selection.
- default mode bmc, jobs 1. Writes `formal/results/<run_id>/{summary.json,report.md}` plus per-case
  sby work directories; counterexample/cover traces are `engine_*/trace*.vcd`.
- requires the `formal` toolchain group (sby, yosys, z3); no simulator needed.

## regress

`dv regress [-l <testlist>] [--dut] [--tag a,b] [--exclude-tag c] [--jobs <n>] [--retries <n>]
[--retry-all] [--seed-base <n>] [--timeout <s>] [--wave] [--wave-on-fail] [--only-failed <run_id>]
[--list] [--junit <path>] [--all] [--cov]`
- default testlist `regress/testlists/<dut>_smoke.yaml`, default timeout 600 s, retries 0.
- `--retries` retries crash/timeout jobs only; `--retry-all` also retries real FAIL jobs.
- `--wave-on-fail` re-runs failing jobs with waveform; `--only-failed` re-runs the bad jobs of a
  previous run id.
- writes `regress/results/<run_id>/{summary.json,report.md,runs/...}` and appends
  `regress/results/history.jsonl`. `summary.json` holds `counts`, `clusters` (failure signatures)
  and one record per job with `kind`, `verdict`, `reason`, `error_id`, `error_msg`, `error_line`,
  `log`, `wave`, `run_dir`, `attempts`, `nondeterministic`.

## coverage

`dv coverage [--dut] [--config] [--run-id <id>] [--dat <file>]... [--all-configs] [--annotate]
[--list]`
- default run id: latest regress run that has coverage. `--dat` bypasses the result library.
- several configs in the data source require `--config` or `--all-configs` (different `params`
  compile different point sets, so summing them silently is wrong).
- Verilator only; other backends report "not implemented".
- writes `coverage/results/<run_id>/{summary.json,report.md,merged.dat,scoped.dat,coverage.info}`;
  `--annotate` adds `annotate/`. Thresholds and scope come from `coverage/<dut>.yaml`.

## gate

`dv gate [--dut] [--tier {smoke,nightly,weekend}] [--regress <id>] [--formal <id>]
[--coverage <id>] [--list]`
- pure checker: reads existing artifacts plus `testplan/` and `signoff/<dut>.yaml`; never re-runs.
- defaults: tier from `signoff/<dut>.yaml` else `nightly`; regress = latest run of that tier;
  formal/coverage = latest run. Missing data source is FAIL.
- four gates: regress, coverage, formal, review. Waivers live in `signoff/<dut>.yaml` and must have
  a non-expired `expires`.
- writes `signoff/results/<dut>_gate_<date>_<hash6>/{summary.json,report.md}` and appends
  `signoff/results/history.jsonl`. `--list` only prints data sources and check items.

## testplan

`dv testplan check [file]` — consistency rules over `testplan/`, `tests/`, `tb/<dut>/configs/` and
`regress/testlists/`; prints `testplan check: OK|FAIL`, exit 1 on FAIL.
`dv testplan md [file] [--out <path>]` — derived markdown view, stdout by default. Never edit the
rendered output; the yaml is the single source of truth.
