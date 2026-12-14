# Flow troubleshooting (before / around the simulation)

Runtime FAIL root-cause analysis belongs to `dvstack-debug`. Error strings are quoted verbatim
from the tools; the manuals are Chinese, so the literals stay as-is inside code spans.

## Toolchain and environment

| Symptom | Cause | Fix |
|---|---|---|
| toolchain mismatch warning at startup | installed tool version differs from `toolchain.yaml` | install the declared version; `--strict` makes this an error. Never edit `toolchain.yaml` from a user repo |
| `no waveform viewer available; toolchain.yaml waveform has [...]` | neither surfer nor verdi installed | install one, or parse the waveform with the `dvstack-debug` probe |
| Verilator binary hangs / is killed when run from `/tmp` | dyld issue on this machine | always run under a project directory |
| formal refuses to start | `formal` group missing (sby / yosys / z3) | install the group; formal needs no simulator |

## sync and lock

| Symptom | Cause | Fix |
|---|---|---|
| build cannot find uvm_pkg or a component package | `dv sync` not run after editing `dv.toml` | `dv sync`, then check `dv.lock` |
| sha256 mismatch on a `kind: lib` component | upstream content changed | re-pin the version in `dv.toml`; do not hand-edit `dv.lock` |
| a `kind: vip` component has no sha256 in `dv.lock` | expected: framework-shipped VIPs are only registered | nothing to fix |

## lint structure

| Error | Fix |
|---|---|
| `expected exactly one class, found N` | one class per case file |
| `class X does not match file name` | rename the class to the file stem |
| `test must extend dvstack_base_test (directly or via another test)` | inherit from the base test or from another compliant test |
| `overriding <phase>_phase is not allowed; use hooks` | implement the hook instead (`build_env`, `run_test_sequence`, `drive_item`, `observe`, ...) |
| `run_test() is only allowed in tb/<dut>/top/<dut>_top.sv` | move it to the top |
| `$finish` / `$fatal` / `$value$plusargs` / `$test$plusargs` is not allowed in user code | the base test owns termination; parameters go through the cfg object |
| `config_db scope must be exact (no wildcard)` | use the exact scope `"uvm_test_top"` and an exact key |
| `import "DPI-C" is only allowed in tb/<dut>/** and tests/<dut>/c/**` | move the import |
| `missing c_cases/<dut>/selftest/<case>/<case>.c` | every C case needs its self-checking entry |
| `main() is not allowed in c_cases; the entry is <case>_main` | rename to `int <case>_main(void)` |
| `simulator header not allowed in c_cases` | use `dvstack_c_plat.h` only |
| `<sym> is DPI-visible and must keep C linkage` | declare it with `DVSTACK_C_API` |
| `_main entry is only allowed in c_cases/<dut>/selftest/<case>/` | `_shared` holds reusable drivers, not entries |

## filelist and build

| Symptom | Cause | Fix |
|---|---|---|
| `absolute path not allowed` / `'..' not allowed` / `path not found` | design filelist violates the contract | paths relative to the filelist's own directory, existing, no `..` |
| `option not allowed in design filelist: -f` (or `-G`, `-pvalue`, `-parameters`) | only `+define+`, `-define`, `+incdir+`, `-v`, `-y` are allowed | top-level parameters go to tb config `params:` |
| `define X: tb config has …, design … has …` | same define, different values | unify the value or drop it from the design filelist |
| tb config `params:` has no effect | `<dut>_top` has no parameter of that name, or the wrapper hardcodes a value | fix the parameter chain (`docs/design_onboarding.md` §3, `参数与 define 归属`) |
| DUT port left unconnected but compile passes | `dv build` uses `-Wno-lint -Wno-fatal` | cross-check with `verilator --lint-only -Wall -f build/<dut>/<cfg>/files.f --top-module <dut>_top` |
| bind assertions seem inert | assertions not enabled | Verilator: `dv build` adds `--assert`; VCS side is unverified |

## run

| Symptom | Cause | Fix |
|---|---|---|
| `--config required` | several yaml files in `tb/<dut>/configs/` | pass `--config`, or merge configs |
| `test X not found under tests/<dut>/{directed,random,c}` | case name or directory wrong | the message lists available cases |
| `kind=timeout` | simulation exceeded `--timeout` | raise the timeout, or debug a hang (`dvstack-debug`) |
| `kind=crash`, `no DV_RESULT line in sim.log` | elaboration/runtime crash before report_phase | read `sim.log` from the top; see `dvstack-debug` |
| `c case did not report DV_STATUS_PASS` | C side never called `dv_status`, or returned non-pass | the C entry must report its verdict |

## coverage

| Symptom | Cause | Fix |
|---|---|---|
| `没有带 coverage 的 regress run；先跑 dv regress --cov，或用 --dat 指定 dat 文件` | collection was off | `dv regress --cov`, or pass `--dat` |
| `coverage dat 不存在: <path>` | wrong `--dat`, or artifacts cleaned | re-run with `--cov` |
| `数据源含多个 config [...]；用 --config 选一个，或 --all-configs 跨 config 合并` | different `params` compile different point sets | pick one config, or merge explicitly |
| `<backend> 后端未实现覆盖率收敛；dv coverage 目前只支持 verilator` | `project.sim` is not verilator | use Verilator for coverage |
| `coverage/<dut>.yaml: 未知键 [...]` / `thresholds.line 必须是 0..100 的数或 null` | settings file typo | fix per the message |
| all functional rows are gaps, report shows COVERIGN | coverpoint references an outer class member | use `with function sample(...)` (`docs/coverage_guide.md` §3.3) |

## formal

| Symptom | Cause | Fix |
|---|---|---|
| `property 里没有 assert；零 assert 会让 sby 平凡通过` | only cover/assume present | add an assert, or use `--mode cover` |
| `property 里没有 cover；零 cover 会让 sby 平凡通过` | cover mode without cover | add `cover`, or `--mode bmc` |
| `端口 X 在 DUT 里既不是端口也不是内部信号` | typo or hierarchical reference | port names must equal DUT ports or internal signals; array element as `\mem[0] ` |
| `端口 X 位宽 N 与 DUT 的 M 不一致` | width mismatch after a parameter change | fix the property width or match the config |
| `端口 X 方向是 output；property 模块只允许 input 端口` | output declared | make it input |
| `-v / -y 在 formal 下不支持` | library search in the design filelist | list the needed modules explicitly |
| `cex` at step 0/1 | registers unconstrained at init | add a reset assume, or gate the assertion with `prev_rst_n` |
| `--mode prove` gives `unknown` | induction not closed | strengthen invariants, or accept `bounded_pass` and declare it |

## gate

| Symptom | Cause | Fix |
|---|---|---|
| `没有 dut=… tier=nightly 的 regress run` | that tier never ran | run it, or change `--tier` / `signoff/<dut>.yaml` |
| `testlist 已改动（run … ≠ 当前 …）` | results are not from the current testlist | re-run `dv regress` |
| `没有 coverage run` | no `dv coverage` artifact | `dv regress --cov` then `dv coverage` |
| `status=bounded_pass（depth=20）不是显式声明的 expect` | bounded pass not declared | write `expect: bounded_pass` in `formal/<dut>.yaml`, or add a waiver |
| `该 case 不在这次 formal run 里` | last formal run was a `-t` subset | re-run the full set |
| `status=draft，签核要求至少 reviewed` | testplan not reviewed | review, then raise `status` |
| `waivers[0].expires 必须是 YYYY-MM-DD` | malformed waiver | fix the field; expired waivers block, they do not downgrade |
| `没有对应的不达标项（僵尸 waiver，建议删除）` | waiver references nothing | delete it |

## Manuals

`docs/design_onboarding.md` §6 (`常见报错对照`), `docs/coverage_guide.md` §6,
`docs/formal_guide.md` §6, `docs/gate_guide.md` §6, `docs/c_case_guide.md` §7 (`排错`),
`docs/vip_guide.md` §6 and `docs/ral_guide.md` §5 (`排查清单`), `docs/soc_guide.md` §8
(`限制与排查`).
