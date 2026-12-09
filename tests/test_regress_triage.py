import unittest

from dvstack.regress import triage

LOG = """UVM_INFO @ 0: reporter [RPTST] Running test
UVM_ERROR tb/demo/env/demo_pkg.sv(42) @ 120: uvm_test_top.env.scb [SCB_MISMATCH] data 0xdeadbeef != 0x1234 at addr 4096
UVM_ERROR tb/demo/env/demo_pkg.sv(42) @ 320: uvm_test_top.env.scb [SCB_MISMATCH] data 0xbeef != 0x99 at addr 8192
DV_RESULT: TEST=t CONFIG=c SEED=1 STATUS=FAIL
"""


class TriageTest(unittest.TestCase):
    def test_first_error_uvm(self):
        err = triage.first_error(LOG)
        self.assertEqual(err["id"], "SCB_MISMATCH")
        self.assertIn("0xdeadbeef", err["msg"])
        self.assertIn("demo_pkg.sv(42)", err["line"])

    def test_first_error_crash(self):
        err = triage.first_error("%Error: foo.sv:12: syntax error\nAborted\n")
        self.assertEqual(err["id"], "CRASH")
        self.assertIn("%Error", err["msg"])

    def test_first_error_none(self):
        self.assertIsNone(triage.first_error("all good\n"))

    def test_normalize_merges_instances(self):
        a = triage.normalize("data 0xdeadbeef != 0x1234 at addr 4096 in /tmp/run/x.sv")
        b = triage.normalize("data 0xbeef != 0x99 at addr 8192 in /tmp/run/y.sv")
        self.assertEqual(a, b)
        self.assertIn("0xX", a)
        self.assertIn("PATH", a)

    def test_signature(self):
        err = triage.first_error(LOG)
        self.assertEqual(triage.signature("fail", err, ""),
                         triage.signature("fail", triage.first_error(LOG), ""))
        self.assertEqual(triage.signature("crash", None, "no DV_RESULT line in sim.log"),
                         "crash|no DV_RESULT line in sim.log")

    def test_cluster_groups_and_sorts(self):
        results = [
            {"verdict": "bad", "kind": "fail", "cluster": "fail|A|x", "test": "t1", "config": "c1",
             "seed": 1, "tp": "TP-demo-01.01", "log": "l1", "error_id": "A", "error_msg": "x",
             "error_line": "line1", "reason": ""},
            {"verdict": "bad", "kind": "fail", "cluster": "fail|A|x", "test": "t2", "config": "c2",
             "seed": 2, "tp": "TP-demo-01.01", "log": "l2", "error_id": "A", "error_msg": "x",
             "error_line": "line2", "reason": ""},
            {"verdict": "bad", "kind": "timeout", "cluster": "timeout|timeout", "test": "t3",
             "config": "c1", "seed": 1, "tp": "", "log": "l3", "error_id": "", "error_msg": "",
             "error_line": "", "reason": "timeout"},
            {"verdict": "ok", "kind": "pass", "cluster": "pass|", "test": "t4", "config": "c1",
             "seed": 1, "tp": "", "log": "l4", "reason": ""},
        ]
        clusters = triage.cluster(results)
        self.assertEqual([c["sig"] for c in clusters], ["fail|A|x", "timeout|timeout"])
        top = clusters[0]
        self.assertEqual(top["count"], 2)
        self.assertEqual(top["tests"], ["t1", "t2"])
        self.assertEqual(top["configs"], ["c1", "c2"])
        self.assertEqual(top["seeds"], [1, 2])
        self.assertEqual(top["tps"], ["TP-demo-01.01"])
        self.assertEqual(top["example"]["log"], "l1")


if __name__ == "__main__":
    unittest.main()
