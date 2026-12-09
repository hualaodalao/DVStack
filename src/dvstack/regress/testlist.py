import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from ..flow import FlowError
from ..flow.config import list_configs
from ..flow.run import find_test

TIERS = ("smoke", "nightly", "weekend")
TOP_KEYS = {"dut", "tier", "defaults", "tests"}
DEFAULTS_KEYS = {"configs", "seeds", "seed_base", "iterations", "retries", "timeout"}
ENTRY_KEYS = {"test", "tp", "configs", "seeds", "seed_base", "iterations", "retries",
              "timeout", "tags", "expect"}
CASE_RE = re.compile(r"^(?P<dut>\w+)_tp(?P<nn>\d+)_(?P<mm>\d+)_(?:dir|rand|c|formal)_\d+$")
TP_RE = re.compile(r"^TP-(?P<dut>\w+)-(?P<nn>\d+)\.(?P<mm>\d+)$")


@dataclass(frozen=True)
class Job:
    dut: str
    test: str
    tp: str
    config: str
    seed: int
    iteration: int
    iterations: int
    tags: tuple[str, ...]
    expect: str
    retries: int
    timeout: int

    @property
    def label(self) -> str:
        suffix = f" i{self.iteration}" if self.iterations > 1 else ""
        return f"{self.test} cfg={self.config} seed={self.seed}{suffix}"


def load_testlist(path: Path) -> dict:
    if not path.is_file():
        raise FlowError(f"testlist not found: {path}")
    text = path.read_text()
    data = yaml.safe_load(text) or {}
    if not isinstance(data, dict):
        raise FlowError(f"{path.name}: testlist must be a mapping")
    return {"path": path, "sha256": hashlib.sha256(text.encode()).hexdigest(), "data": data}


def _unknown(where: str, data: dict, allowed: set[str]) -> None:
    extra = sorted(set(data) - allowed)
    if extra:
        raise FlowError(f"{where}: unknown key(s) {extra}; allowed: {sorted(allowed)}")


def _int(where: str, key: str, value, default: int, minimum: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise FlowError(f"{where}: {key} must be an integer >= {minimum}, got {value!r}")
    return value


def _str_list(where: str, key: str, value) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise FlowError(f"{where}: {key} must be a list of strings, got {value!r}")
    return list(value)


def _configs(where: str, value, available: list[str]) -> list[str]:
    if value is None or value == "all":
        return sorted(available)
    names = _str_list(where, "configs", value)
    if not names:
        raise FlowError(f"{where}: configs must be 'all' or a non-empty list")
    missing = [c for c in names if c not in available]
    if missing:
        raise FlowError(f"{where}: config(s) {missing} not in tb configs {available}")
    return sorted(set(names))


def _seeds(where: str, value, base: int) -> list[int]:
    if value is None:
        value = 1
    if isinstance(value, int) and not isinstance(value, bool):
        if value < 1:
            raise FlowError(f"{where}: seeds must be >= 1, got {value}")
        return [base + i for i in range(value)]
    if (isinstance(value, list) and value
            and all(isinstance(v, int) and not isinstance(v, bool) for v in value)):
        return sorted(set(value))
    raise FlowError(f"{where}: seeds must be a positive integer or a non-empty list of "
                    f"integers, got {value!r}")


def _tp(where: str, dut: str, test: str, value) -> str:
    if value is None:
        m = CASE_RE.match(test)
        if not m or m["dut"] != dut:
            raise FlowError(f"{where}: cannot derive tp from test name '{test}'; "
                            f"add tp: TP-{dut}-<nn>.<mm>")
        return f"TP-{dut}-{m['nn']}.{m['mm']}"
    m = TP_RE.match(str(value))
    if not m or m["dut"] != dut:
        raise FlowError(f"{where}: tp '{value}' must look like TP-{dut}-<nn>.<mm>")
    return str(value)


def expand(root: Path, project: dict, tl: dict, *, tags: tuple[str, ...] = (),
           exclude_tags: tuple[str, ...] = (), seed_base: int | None = None,
           retries: int = 0, timeout: int = 600) -> tuple[list[Job], list[str]]:
    """testlist → job 列表（test × config × seed × iteration），顺序固定便于 diff。"""
    want_tags, drop_tags = set(tags), set(exclude_tags)
    path, data = tl["path"], tl["data"]
    name = path.name
    _unknown(name, data, TOP_KEYS)

    dut = data.get("dut")
    duts = project.get("project", {}).get("duts", [])
    if dut not in duts:
        raise FlowError(f"{name}: dut {dut!r} not in dv.toml project.duts {duts}")
    tier = data.get("tier")
    if tier not in TIERS:
        raise FlowError(f"{name}: tier {tier!r} must be one of {list(TIERS)}")

    defaults = data.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise FlowError(f"{name}: defaults must be a mapping")
    _unknown(f"{name}: defaults", defaults, DEFAULTS_KEYS)
    d_base = _int(f"{name}: defaults", "seed_base", defaults.get("seed_base"), 1, 0)
    d_iter = _int(f"{name}: defaults", "iterations", defaults.get("iterations"), 1, 1)
    d_retries = _int(f"{name}: defaults", "retries", defaults.get("retries"), retries, 0)
    d_timeout = _int(f"{name}: defaults", "timeout", defaults.get("timeout"), timeout, 1)

    entries = data.get("tests")
    if not isinstance(entries, list) or not entries:
        raise FlowError(f"{name}: tests must be a non-empty list")

    available = list_configs(root, dut) or ["default"]
    jobs: list[Job] = []
    warnings: list[str] = []
    seen: set[tuple] = set()
    for idx, entry in enumerate(entries):
        where = f"{name}: tests[{idx}]"
        if not isinstance(entry, dict):
            raise FlowError(f"{where}: entry must be a mapping")
        _unknown(where, entry, ENTRY_KEYS)
        test = entry.get("test")
        if not isinstance(test, str) or not test:
            raise FlowError(f"{where}: test is required")
        try:
            find_test(root, dut, test)
        except FlowError as e:
            raise FlowError(f"{where}: {e}") from None
        tp = _tp(where, dut, test, entry.get("tp"))
        configs = _configs(where, entry.get("configs", defaults.get("configs")), available)
        base = _int(where, "seed_base", entry.get("seed_base"),
                    d_base if seed_base is None else seed_base, 0)
        seeds = _seeds(where, entry.get("seeds", defaults.get("seeds")), base)
        iterations = _int(where, "iterations", entry.get("iterations"), d_iter, 1)
        entry_tags = tuple(_str_list(where, "tags", entry.get("tags")))
        expect = entry.get("expect", "pass")
        if expect not in ("pass", "fail"):
            raise FlowError(f"{where}: expect must be 'pass' or 'fail', got {expect!r}")
        n_retries = _int(where, "retries", entry.get("retries"), d_retries, 0)
        t_timeout = _int(where, "timeout", entry.get("timeout"), d_timeout, 1)

        for cfg in configs:
            for seed in seeds:
                for it in range(1, iterations + 1):
                    job = Job(dut=dut, test=test, tp=tp, config=cfg, seed=seed, iteration=it,
                              iterations=iterations, tags=entry_tags, expect=expect,
                              retries=n_retries, timeout=t_timeout)
                    if want_tags and not want_tags & set(entry_tags):
                        continue
                    if drop_tags & set(entry_tags):
                        continue
                    key = (test, cfg, seed, it)
                    if key in seen:
                        warnings.append(f"{where}: duplicate job {key} dropped")
                        continue
                    seen.add(key)
                    jobs.append(job)

    if not jobs:
        raise FlowError(f"{name}: no job left after tag filtering")
    return jobs, warnings


def jobs_from_summary(summary: dict) -> list[Job]:
    """--only-failed：把上次回归里 verdict=bad 的 job 重建出来。"""
    jobs = []
    for r in summary.get("results", []):
        if r.get("verdict") != "bad":
            continue
        jobs.append(Job(dut=r["dut"], test=r["test"], tp=r.get("tp", ""), config=r["config"],
                        seed=r["seed"], iteration=r.get("iteration", 1),
                        iterations=r.get("iterations", 1), tags=tuple(r.get("tags", ())),
                        expect=r.get("expect", "pass"), retries=r.get("retries", 0),
                        timeout=r.get("timeout", 600)))
    return jobs
