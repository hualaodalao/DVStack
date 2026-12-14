"""wave_probe 的机械验证：VCD 解析、选择器、FSDB 转换分支（fake converter）、格式边界。

真实素材用仓库内已有的 formal 反例 trace；FSDB 本机造不出来，用假转换器验证命令拼装与衔接。
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills" / "dvstack-debug" / "scripts" / "wave_probe.py"
REAL_VCD = (ROOT / "examples/ref_subsystem/formal/results/refsub_formal_20261211_e49c47_r4"
            / "refsub/cfg_default/refsub_tp04_03_formal_01/engine_0/trace.vcd")

spec = importlib.util.spec_from_file_location("wave_probe", PROBE)
wave_probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wave_probe)

FIXTURE = """$version test $end
$timescale 1ns $end
$scope module top $end
$var wire 1 ! clk $end
$var wire 8 n0 addr [7:0] $end
$var wire 1 n1 valid $end
$scope module dut $end
$var wire 1 n2 inner $end
$upscope $end
$upscope $end
$enddefinitions $end
$dumpvars
0!
b00000000 n0
0n1
0n2
$end
#0
0!
#5
1!
b00000100 n0
1n1
#10
0!
0n1
1n2
#15
1!
b00001000 n0
#20
0!
0n2
"""


def run_probe(*argv):
    return subprocess.run([sys.executable, str(PROBE), *argv],
                          capture_output=True, text=True)


class TestVcd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vcd = Path(self.tmp.name) / "t.vcd"
        self.vcd.write_text(FIXTURE)

    def test_header_and_list(self):
        v = wave_probe.Vcd(self.vcd)
        self.assertEqual(v.timescale, "1ns")
        self.assertEqual(v.ns_per_tick, 1.0)
        self.assertEqual(len(v.signals), 4)
        paths = {s.path for s in v.signals}
        self.assertIn("top.dut.inner", paths)
        self.assertIn("top.addr[7:0]", paths)

    def test_select_by_scope_and_name(self):
        v = wave_probe.Vcd(self.vcd)
        self.assertEqual([s.path for s in v.select(scope="top.dut")], ["top.dut.inner"])
        # 向量名带位宽后缀，去掉后缀的路径与叶子名都要能选中
        self.assertEqual([s.path for s in v.select(signals="addr")], ["top.addr[7:0]"])
        self.assertEqual([s.path for s in v.select(signals="top.addr")], ["top.addr[7:0]"])
        self.assertEqual([s.path for s in v.select(signals="top.addr[7:0]")], ["top.addr[7:0]"])
        self.assertEqual(len(v.select(pattern=r"top\.(clk|valid)")), 2)
        with self.assertRaises(wave_probe.ProbeError):
            v.select(signals="nope")

    def test_at_carries_last_value(self):
        v = wave_probe.Vcd(self.vcd)
        ids = {s.id for s in v.select(signals="top.addr,top.valid")}
        state = v.value_at(ids, 12, 10000)
        by_path = {v.by_id[i].path: val for i, (_, val) in state.items()}
        self.assertEqual(by_path["top.addr[7:0]"], "00000100")
        self.assertEqual(by_path["top.valid"], "0")

    def test_window_transitions(self):
        v = wave_probe.Vcd(self.vcd)
        ids = {s.id for s in v.select(signals="top.valid")}
        got = [(t, val) for t, _, val in v.changes(ids, 0, 20, 10000)]
        self.assertEqual(got, [(0, "0"), (5, "1"), (10, "0")])

    def test_edges_and_truncation(self):
        v = wave_probe.Vcd(self.vcd)
        sid = v.select(signals="top.clk")[0].id
        self.assertEqual([t for t, _, _ in v.changes({sid}, 0, None, 10000)], [0, 5, 10, 15, 20])
        list(v.changes({sid}, 0, None, 2))
        self.assertTrue(v.truncated)

    def test_cli_modes_and_json(self):
        r = run_probe(str(self.vcd), "--at", "12", "--signals", "top.addr", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["values"][0]["value"], "00000100")
        r = run_probe(str(self.vcd), "--window", "0", "20", "--signals", "top.valid")
        self.assertIn("transitions: 3", r.stdout)
        r = run_probe(str(self.vcd), "--edges", "top.clk")
        self.assertIn("5 edges", r.stdout)
        r = run_probe(str(self.vcd), "--timescale")
        self.assertIn("1ns", r.stdout)

    def test_cli_rejects_bad_usage(self):
        self.assertEqual(run_probe(str(self.vcd)).returncode, 2)
        self.assertEqual(run_probe(str(self.vcd), "--list", "--timescale").returncode, 2)
        self.assertEqual(run_probe(str(self.vcd), "--at", "5").returncode, 2)  # no selection
        self.assertEqual(run_probe(str(self.vcd), "--at", "x", "--signals", "top.clk").returncode, 2)
        self.assertEqual(run_probe("/nonexistent.vcd", "--list").returncode, 2)

    def test_unsupported_formats_are_explicit(self):
        for suffix in (".fst", ".ghw", ".fsdb"):
            p = Path(self.tmp.name) / f"x{suffix}"
            p.write_bytes(b"\x00")
            r = run_probe(str(p), "--list")
            self.assertEqual(r.returncode, 2)
            if suffix == ".fsdb":
                self.assertIn("selector", r.stderr)
            else:
                self.assertIn("pywellen", r.stderr)


class TestFsdbConversion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.fsdb = self.work / "trace.fsdb"
        self.fsdb.write_bytes(b"not a real fsdb")
        self.log = self.work / "calls.log"
        self.conv = self.work / "fsdb2vcd"
        # 假转换器：记录 argv，并按 -o 写出一份已知 VCD
        self.conv.write_text(
            "#!" + sys.executable + "\n"
            "import sys, pathlib\n"
            f"pathlib.Path({str(self.log)!r}).open('a').write(' '.join(sys.argv[1:]) + '\\n')\n"
            "out = pathlib.Path(sys.argv[sys.argv.index('-o') + 1])\n"
            f"out.write_text({FIXTURE!r})\n"
        )
        self.conv.chmod(0o755)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_command_pushdown(self):
        r = run_probe(str(self.fsdb), "--list", "--fsdb2vcd", str(self.conv),
                      "--tmpdir", str(self.work), "--scope", "/top/dut", "--level", "1",
                      "--window", "5", "20", "--time-unit", "ns")
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = self.calls()[0]
        self.assertIn("-s /top/dut", argv)
        self.assertIn("-level 1", argv)
        self.assertIn("-bt 5ns -et 20ns", argv)
        self.assertIn("-o ", argv)
        self.assertIn("top.dut.inner", r.stdout)

    def test_signals_pushdown(self):
        r = run_probe(str(self.fsdb), "--at", "12", "--fsdb2vcd", str(self.conv),
                      "--tmpdir", str(self.work), "--signals", "/top/addr,/top/valid")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("-s /top/addr /top/valid", self.calls()[0])

    def test_requires_selector(self):
        r = run_probe(str(self.fsdb), "--list", "--fsdb2vcd", str(self.conv),
                      "--tmpdir", str(self.work))
        self.assertEqual(r.returncode, 2)
        self.assertIn("selector", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_intermediate_removed_by_default(self):
        run_probe(str(self.fsdb), "--list", "--fsdb2vcd", str(self.conv),
                  "--tmpdir", str(self.work), "--scope", "/top")
        self.assertEqual(list(self.work.glob("*.vcd")), [])

    def test_keep_converted(self):
        r = run_probe(str(self.fsdb), "--list", "--fsdb2vcd", str(self.conv),
                      "--tmpdir", str(self.work), "--scope", "/top", "--keep-converted")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("converted:", r.stderr)
        self.assertEqual(len(list(self.work.glob("*.vcd"))), 1)

    def test_cache_reuses_conversion(self):
        for _ in range(2):
            r = run_probe(str(self.fsdb), "--list", "--fsdb2vcd", str(self.conv),
                          "--tmpdir", str(self.work), "--scope", "/top", "--cache")
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(len(list(self.work.glob("*.vcd"))), 1)

    def test_converter_failure_is_loud(self):
        bad = self.work / "bad2vcd"
        bad.write_text("#!" + sys.executable + "\nimport sys\nprint('license checkout failed', file=sys.stderr)\nsys.exit(3)\n")
        bad.chmod(0o755)
        r = run_probe(str(self.fsdb), "--list", "--fsdb2vcd", str(bad),
                      "--tmpdir", str(self.work), "--scope", "/top")
        self.assertEqual(r.returncode, 2)
        self.assertIn("fsdb2vcd failed", r.stderr)
        self.assertIn("license checkout failed", r.stderr)

    def test_missing_converter_message(self):
        env = dict(os.environ)
        env.pop("VERDI_HOME", None)
        env.pop("NOVAS_HOME", None)
        empty = self.work / "emptybin"
        empty.mkdir()
        env["PATH"] = str(empty)
        r = subprocess.run([sys.executable, str(PROBE), str(self.fsdb), "--list",
                            "--scope", "/top", "--tmpdir", str(self.work)],
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("fsdb2vcd not found", r.stderr)
        self.assertIn("VERDI_HOME", r.stderr)


@unittest.skipUnless(REAL_VCD.is_file(), "real formal trace not present")
class TestRealTrace(unittest.TestCase):
    def test_list_and_query(self):
        r = run_probe(str(REAL_VCD), "--list", "--filter", r"^dvstack_formal_top\.clk$")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("dvstack_formal_top.clk", r.stdout)
        r = run_probe(str(REAL_VCD), "--timescale", "--json")
        self.assertEqual(json.loads(r.stdout)["timescale"], "1ns")
        r = run_probe(str(REAL_VCD), "--at", "0", "--signals", "dvstack_formal_top.arvalid")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("arvalid", r.stdout)


if __name__ == "__main__":
    unittest.main()
