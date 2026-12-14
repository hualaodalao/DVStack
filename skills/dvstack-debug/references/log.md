# Logs, verdicts and triage

Sources: `src/dvstack/flow/run.py`, `src/dvstack/regress/triage.py`,
`src/dvstack/regress/runner.py`, `src/dvstack/regress/report.py`.

## Where the log is

| Produced by | Path |
|---|---|
| `dv run` | `regress/results/runs/<dut>/<cfg>/<test>_s<seed>/sim.log` |
| `dv regress` | `regress/results/<run_id>/runs/<dut>/<cfg>/<job>/sim.log` |
| result summary | same directory, `result.yaml` |

`sim.log` is the simulator's stdout and stderr merged. `result.yaml` fields:
`test`, `config`, `seed`, `status`, `compared`, `mismatches`, `uvm_errors`, `c_status`.

## How the verdict is derived

`DV_RESULT_RE` matches `DV_RESULT: TEST=<id> CONFIG=<cfg> SEED=<n> STATUS=<PASS|FAIL>`:

| Condition | `kind` | `reason` |
|---|---|---|
| killed by `--timeout` | `timeout` | `timeout` |
| no DV_RESULT line | `crash` | `no DV_RESULT line in sim.log` |
| STATUS=PASS and rc 0 | `pass` | — |
| anything else | `fail` | — |
| `pass` but a c case with `c_status != 1` | `fail` | `c case did not report DV_STATUS_PASS` |

`verdict = ok` iff `kind == job.expect`. So a negative case declared `expect: fail` is an **ok** job
when it fails. Always check `verdict` and `expect` before calling something a bug.

The verdict is written by `dvstack_base_test::report_phase`:
`STATUS = (UVM_ERROR+FATAL == 0 && dvstack_metrics::mismatches == 0) ? PASS : FAIL`, and FAIL ends
with `$fatal(1)` so the process exit code is non-zero.

## First error, not last

`triage.first_error()` searches `UVM_(ERROR|FATAL) <file>(<line>) @ <time>: <reporter> [<id>] <msg>`
and keeps the **first** match, truncating the message to 120 characters. If there is none, it falls
back to the first crash line matching `%Error`, `%Fatal`, `Fatal`, `Segmentation fault`, `Aborted`,
an assertion failure, or `command not found` (id `CRASH`).

```sh
grep -n -m5 -E "UVM_(ERROR|FATAL)|%Error|%Fatal|Segmentation fault|Assertion" <run_dir>/sim.log
```

Everything after the first error is usually cascade — especially with a checker whose model stopped
advancing (see `skills/dvstack-tb/references/soc.md`).

## Clusters

`triage.normalize()` replaces paths with `PATH`, hex literals with `0xX` and bare numbers with `N`,
so the same failure at different addresses/seeds collapses into one signature:
`<kind>|<error_id>|<normalized msg>`. `summary.json.clusters` lists them, most frequent first, each
with an example job and its log path. Debug one representative per cluster.

## summary.json

Top level: `run_id`, `dvstack_version`, `started_at`, `finished_at`, `duration_s`, `testlist`,
`toolchain`, `jobs_parallel`, `counts`, `clusters`, `results`, `run_dir`.

Per job: `dut`, `test`, `tp`, `config`, `seed`, `iteration`, `iterations`, `tags`, `expect`,
`retries`, `timeout`, `kind`, `verdict`, `rc`, `timed_out`, `reason`, `attempts`, `seconds`,
`nondeterministic`, `run_dir`, `log`, `wave`, `coverage`, `error_id`, `error_msg`, `error_line`,
`cluster`.

`report.md` sections: failure clusters, failure details (log path + reproduction command), per
testpoint/config summary, expected-fail, and all jobs with `--all`. The reproduction command in the
report already includes `dv wave --run-dir <dir>` when a waveform exists.

## Reproducing

```sh
dv run -t <case> --config <cfg> --seed <s> --wave --timeout 600
dv regress --only-failed <run_id> --wave-on-fail
dv regress -l <testlist> --retries 2          # retry crash/timeout only
dv regress -l <testlist> --retry-all          # also retry real FAIL
```

`nondeterministic` marks a job whose attempts disagreed — treat it as a reproducibility problem
before chasing a functional cause. `run_id` is `<dut>_<tier>_<YYYYMMDD>_<hash6>`; re-running the
same id appends `_r2`, `_r3`. `regress/results/history.jsonl` is the append-only history.

## C-side verdict

`dvstack_metrics::c_status`: -1 not reported, 0 RUNNING, 1 PASS, 2 FAIL. The bridge writes it after
the C thread finishes. A c case that never reports is a FAIL even if SV saw no error, and
`flow/run.py` enforces that independently of the SV verdict.
