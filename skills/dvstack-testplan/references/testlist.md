# Testlists and regression expansion

Implemented in `src/dvstack/regress/testlist.py` and `runner.py`. Schema reference:
`docs/framework_spec.md` §12.4, template `src/dvstack/templates/testlist/smoke.yaml.tmpl`.

## Schema

Top-level keys (unknown keys are an error): `dut`, `tier`, `defaults`, `tests`.

`defaults` keys: `configs`, `seeds`, `seed_base`, `iterations`, `retries`, `timeout`.

Per-entry keys: `test`, `tp`, `configs`, `seeds`, `seed_base`, `iterations`, `retries`, `timeout`,
`tags`, `expect`. An entry overrides the defaults.

```yaml
dut: refsub
tier: smoke
defaults: {configs: [cfg_default], seeds: 1}
tests:
  - test: refsub_tp01_01_dir_01
    tp: TP-refsub-01.01
  - test: refsub_tp01_01_rand_01
    tp: TP-refsub-01.01
    seeds: 3
  - test: refsub_tp02_02_dir_01     # negative case
    tp: TP-refsub-02.02
    expect: fail
    tags: [negative]
```

Rules:

- `test` must be registered in the testplan; `tp` must exist there and match the case.
- `configs` is `all` or a non-empty list of names existing in `tb/<dut>/configs/`.
- `seeds` is a positive integer (count, starting at `seed_base`, default 1) or an explicit list of
  positive integers. Seeds start at 1 — seed 0 would make Verilator pick a random seed.
- `iterations` >= 1 repeats the same test/config/seed; `retries` >= 0; `timeout` >= 1 second.
- `expect` is `pass` (default) or `fail`. **Only these two.** Formal expectations such as `cex` or
  `bounded_pass` belong in `formal/<dut>.yaml`, not in a testlist.
- `tags` is a list of strings, used by `--tag` / `--exclude-tag`.

## Expansion

A testlist expands to jobs = test x config x seed x iteration, in a fixed order so runs diff cleanly.
`dv regress --list` prints the expansion without compiling or running.

Job directory: `regress/results/<run_id>/runs/<dut>/<cfg>/<test>_s<seed>[_i<iteration>]`.
Job label in reports: `<test> cfg=<cfg> seed=<seed>[ i<iteration>]`.

`run_id` = `<dut>_<tier>_<YYYYMMDD>_<hash6>` where the hash covers the testlist sha256, the job list
and the framework version. If that directory already exists, `_r2`, `_r3`, ... is appended. Because
the testlist sha256 is inside the id and inside `summary.json`, the signoff gate can detect results
that are not from the current testlist.

## Verdicts, retries, negatives

- `verdict = ok` iff `kind == expect`; otherwise `bad`. A negative case (`expect: fail`) that fails
  is an **ok** job and does not affect the exit code.
- `--retries` retries only `crash` / `timeout` jobs; a real `fail` is not retried unless `--retry-all`.
- `--wave-on-fail` re-runs a failing job with the same seed and a waveform; if attempts disagree the
  job is marked `nondeterministic` — treat it as an environment/reproducibility problem first.
- `--only-failed <run_id>` re-runs just the bad jobs of a previous run.

## Artifacts

`regress/results/<run_id>/{summary.json,report.md,runs/...}` plus an appended line in
`regress/results/history.jsonl` (useful for seeing whether a case fails chronically). `--junit`
additionally writes a JUnit XML; `--all` makes `report.md` list every job, not only bad ones.

## Tiers

`smoke` (one case per testpoint, seed 1, every commit), `nightly` (all cases, several seeds),
`weekend` (nightly + long random + formal). File naming: `regress/testlists/<dut>_<tier>.yaml`.
The signoff gate's tier must match the tier actually run — signing nightly with smoke results is
rejected.
