import tempfile
import unittest
from pathlib import Path

from dvstack.flow import FlowError
from dvstack.flow.config import load_project
from dvstack.regress.testlist import expand, jobs_from_summary, load_testlist
from flowutil import TEST_TMPL, make_repo

BASE = """dut: demo
tier: smoke
defaults: {{configs: all, seeds: {seeds}}}
tests:
{tests}
"""


class TestlistTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = make_repo(Path(self.tmp.name) / "repo", sim="vcs", design=False)
        self.project = load_project(self.root)
        for kind, case in (("random", "demo_tp01_01_rand_01"), ("directed", "demo_tp01_02_dir_01")):
            d = self.root / "tests" / "demo" / kind
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{case}.sv").write_text(TEST_TMPL.format(dut="demo", case=case))
        self.dir = self.root / "regress" / "testlists"
        self.dir.mkdir(parents=True)

    def write(self, text: str) -> dict:
        p = self.dir / "demo_smoke.yaml"
        p.write_text(text)
        return load_testlist(p)

    def expand(self, text: str, **kw):
        return expand(self.root, self.project, self.write(text), **kw)

    def test_defaults_expand(self):
        jobs, warns = self.expand(BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n"))
        self.assertEqual(warns, [])
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual((j.test, j.config, j.seed, j.iteration), ("demo_tp01_01_dir_01", "default", 1, 1))
        self.assertEqual(j.tp, "TP-demo-01.01")
        self.assertEqual((j.expect, j.retries, j.timeout), ("pass", 0, 600))

    def test_seed_sweep_and_base(self):
        text = BASE.format(seeds=1, tests="  - test: demo_tp01_01_rand_01\n    seeds: 3\n")
        jobs, _ = self.expand(text)
        self.assertEqual([j.seed for j in jobs], [1, 2, 3])
        jobs, _ = self.expand(text, seed_base=100)
        self.assertEqual([j.seed for j in jobs], [100, 101, 102])

    def test_explicit_seed_list_ignores_base(self):
        text = BASE.format(seeds=1, tests="  - test: demo_tp01_01_rand_01\n    seeds: [7, 3]\n")
        jobs, _ = self.expand(text, seed_base=100)
        self.assertEqual([j.seed for j in jobs], [3, 7])

    def test_configs_all_and_filter(self):
        cfgs = self.root / "tb" / "demo" / "configs"
        cfgs.mkdir()
        (cfgs / "cfg_b.yaml").write_text("name: cfg_b\n")
        (cfgs / "cfg_a.yaml").write_text("name: cfg_a\n")
        text = BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n")
        jobs, _ = self.expand(text)
        self.assertEqual([j.config for j in jobs], ["cfg_a", "cfg_b"])
        text = BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n    configs: [cfg_b]\n")
        jobs, _ = self.expand(text)
        self.assertEqual([j.config for j in jobs], ["cfg_b"])

    def test_iterations_and_tags(self):
        text = BASE.format(seeds=1, tests=(
            "  - test: demo_tp01_01_rand_01\n    iterations: 2\n    tags: [axi, write]\n"))
        jobs, _ = self.expand(text)
        self.assertEqual([j.iteration for j in jobs], [1, 2])
        self.assertEqual(jobs[0].iterations, 2)
        self.assertEqual(jobs[0].tags, ("axi", "write"))
        self.assertEqual(len(self.expand(text, tags=("axi",))[0]), 2)
        with self.assertRaises(FlowError):
            self.expand(text, exclude_tags=("write",))

    def test_entry_overrides(self):
        text = BASE.format(seeds=1, tests=(
            "  - test: demo_tp01_02_dir_01\n    expect: fail\n    retries: 2\n    timeout: 30\n"))
        j = self.expand(text)[0][0]
        self.assertEqual((j.expect, j.retries, j.timeout), ("fail", 2, 30))

    def test_duplicate_job_warns(self):
        text = BASE.format(seeds=1, tests=(
            "  - test: demo_tp01_01_dir_01\n  - test: demo_tp01_01_dir_01\n"))
        jobs, warns = self.expand(text)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(len(warns), 1)

    def test_rejects(self):
        cases = {
            "unknown key": BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n    confgs: [x]\n"),
            "bad tier": BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n").replace("smoke", "hourly"),
            "missing test": BASE.format(seeds=1, tests="  - test: demo_tp09_09_dir_01\n"),
            "empty tests": "dut: demo\ntier: smoke\ntests: []\n",
            "zero seeds": BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n    seeds: 0\n"),
            "bad expect": BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n    expect: maybe\n"),
            "bad tp": BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n    tp: TP-other-01.01\n"),
            "unknown dut": BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n").replace("dut: demo", "dut: nope"),
            "missing config": BASE.format(seeds=1, tests="  - test: demo_tp01_01_dir_01\n    configs: [cfg_x]\n"),
            "unknown top key": "dut: demo\ntier: smoke\ntests:\n  - test: demo_tp01_01_dir_01\nseeds: 3\n",
        }
        for label, text in cases.items():
            with self.subTest(label):
                with self.assertRaises(FlowError):
                    self.expand(text)

    def test_missing_file(self):
        with self.assertRaises(FlowError):
            load_testlist(self.dir / "nope.yaml")

    def test_jobs_from_summary(self):
        summary = {"results": [
            {"verdict": "bad", "dut": "demo", "test": "t1", "tp": "TP-demo-01.01", "config": "default",
             "seed": 2, "iteration": 1, "iterations": 1, "tags": ["x"], "expect": "pass",
             "retries": 1, "timeout": 30},
            {"verdict": "ok", "dut": "demo", "test": "t2", "config": "default", "seed": 1},
        ]}
        jobs = jobs_from_summary(summary)
        self.assertEqual([j.test for j in jobs], ["t1"])
        self.assertEqual((jobs[0].retries, jobs[0].timeout, jobs[0].tags), (1, 30, ("x",)))


if __name__ == "__main__":
    unittest.main()
