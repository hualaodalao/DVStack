import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

import yaml

from dvstack.cli import main
from dvstack.testplan import check_testplan, load_repo, render_markdown


class TestplanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "demo_dv"
        self.assertEqual(main(["init", str(self.root), "--dut", "workerbee"]), 0)
        self.plan_path = self.root / "testplan" / "workerbee_testplan.yaml"
        self.repo = load_repo(self.root)

    def errors(self, mutate=None):
        if mutate:
            plan = yaml.safe_load(self.plan_path.read_text())
            mutate(plan)
            self.plan_path.write_text(yaml.safe_dump(plan, allow_unicode=True, sort_keys=False))
        errors, _ = check_testplan(self.root, self.plan_path, self.repo)
        return [e for e in errors]

    def tp(self, plan, idx=0):
        return plan["features"][0]["testpoints"][idx]

    def test_fresh_init_passes_with_warning(self):
        errors, warnings = check_testplan(self.root, self.plan_path, self.repo)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("no case registered", warnings[0])

    def test_duplicate_testpoint(self):
        def m(plan):
            plan["features"][0]["testpoints"].append(dict(self.tp(plan)))
        self.assertTrue(any("duplicate testpoint id" in e for e in self.errors(m)))

    def test_case_file_missing(self):
        def m(plan):
            self.tp(plan)["cases"].append("workerbee_tp01_01_rand_02")
        self.assertTrue(any("case file missing" in e for e in self.errors(m)))

    def test_case_kind_not_in_method(self):
        def m(plan):
            self.tp(plan)["cases"].append("workerbee_tp01_01_dir_01")
        self.assertTrue(any("kind 'dir' not in method" in e for e in self.errors(m)))

    def test_case_wrong_testpoint(self):
        def m(plan):
            self.tp(plan)["cases"].append("workerbee_tp01_02_rand_01")
        self.assertTrue(any("does not belong" in e for e in self.errors(m)))

    def test_orphan_case(self):
        (self.root / "tests/workerbee/random/workerbee_tp01_09_rand_01.sv").write_text("")
        self.assertTrue(any("orphan case" in e for e in self.errors()))

    def test_unrecognized_test_file(self):
        (self.root / "tests/workerbee/random/foo.sv").write_text("")
        self.assertTrue(any("unrecognized test file" in e for e in self.errors()))

    def test_bad_coverage_name(self):
        def m(plan):
            self.tp(plan)["coverage"] = ["cg_workerbee_tp01_02.burst_len"]
        self.assertTrue(any("coverage 'cg_workerbee_tp01_02" in e for e in self.errors(m)))

    def test_missing_config(self):
        def m(plan):
            self.tp(plan)["configs"] = ["cfg_nope"]
        self.assertTrue(any("config 'cfg_nope'" in e for e in self.errors(m)))

    def test_bad_priority(self):
        def m(plan):
            self.tp(plan)["priority"] = "P9"
        self.assertTrue(any("priority 'P9'" in e for e in self.errors(m)))

    def test_testlist_unknown_test(self):
        tl = self.root / "regress/testlists/workerbee_smoke.yaml"
        data = yaml.safe_load(tl.read_text())
        data["tests"][0]["test"] = "workerbee_tp01_01_rand_09"
        tl.write_text(yaml.safe_dump(data))
        self.assertTrue(any("not registered" in e for e in self.errors()))

    def test_wrong_dut(self):
        def m(plan):
            plan["dut"] = "other"
        self.assertTrue(any("not in dv.toml" in e for e in self.errors(m)))

    def test_render_markdown(self):
        plan = yaml.safe_load(self.plan_path.read_text())
        md = render_markdown(plan)
        self.assertIn("testpoint 总数 2", md)
        self.assertIn("| priority | P0 1 / P1 1 / P2 0 |", md)
        self.assertIn("| TP-workerbee-01.01 |", md)

    def test_cli_check_and_md(self):
        cwd = os.getcwd()
        os.chdir(self.root)
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(main(["testplan", "check"]), 0)
                self.assertEqual(main(["testplan", "md", "--out", "plan.md"]), 0)
        finally:
            os.chdir(cwd)
        self.assertIn("testplan check: OK", out.getvalue())
        self.assertTrue((self.root / "plan.md").is_file())


if __name__ == "__main__":
    unittest.main()
