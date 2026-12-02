import tempfile
import unittest
from pathlib import Path

from dvstack.cli import main


class InitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "demo_dv"
        rc = main(["init", str(self.root), "--dut", "workerbee"])
        self.assertEqual(rc, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_layout(self):
        for d in [
            "tb/workerbee/top", "tb/workerbee/wrappers", "tb/workerbee/configs", "tb/workerbee/agents", "tb/workerbee/env",
            "tb/soc/env", "tests/workerbee/directed", "tests/workerbee/random", "tests/workerbee/c", "tests/workerbee/formal",
            "c_cases/workerbee/common", "c_cases/workerbee/golden", "c_cases/workerbee/selftest",
            "formal", "testplan", "regress/testlists", "build", "regress/results", "coverage", ".dv",
        ]:
            self.assertTrue((self.root / d).is_dir(), d)

    def test_files_rendered(self):
        toml = (self.root / "dv.toml").read_text()
        self.assertIn('name = "demo_dv"', toml)
        self.assertIn('duts  = ["workerbee"]', toml)
        self.assertTrue((self.root / "tb/workerbee/configs/cfg_example.yaml").is_file())
        self.assertTrue((self.root / ".gitignore").is_file())
        self.assertTrue((self.root / ".agent/CONTEXT.md").is_file())
        mk = (self.root / "Makefile").read_text()
        self.assertIn("DUT ?= workerbee", mk)
        self.assertIn("$(firstword $(notdir", mk)
        self.assertNotIn("$dut", mk)

    def test_refuses_existing(self):
        self.assertEqual(main(["init", str(self.root), "--dut", "x"]), 1)

    def test_sync_placeholder(self):
        self.assertEqual(main(["sync"]), 2)


if __name__ == "__main__":
    unittest.main()
