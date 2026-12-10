import shutil
import tempfile
import unittest
from pathlib import Path

from dvstack.flow import FlowError
from dvstack.flow.config import load_project
from dvstack.formal import elab, plan, sby
from dvstack.formal.runner import run_formal

DUT = "tiny"

DUT_RTL = """module tiny_dut #(
  parameter int W = 8
) (
  input  logic         clk,
  input  logic         rst_n,
  input  logic         en,
  input  logic [W-1:0] din,
  output logic [W-1:0] cnt
);
  logic [W-1:0] shadow;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      cnt    <= '0;
      shadow <= '0;
    end else if (en) begin
      cnt    <= cnt + 1'b1;
      shadow <= din;
    end
  end
endmodule
"""

PREV = """  logic       prev_rst_n = 1'b0;
  logic       prev_en    = 1'b0;
  logic [7:0] prev_cnt   = '0;
  logic [7:0] prev_din   = '0;

  always @(posedge clk) begin
    prev_rst_n <= rst_n;
    prev_en    <= en;
    prev_cnt   <= cnt;
    prev_din   <= din;
"""

PROP_OK = f"""module tiny_tp01_01_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic       en,
  input logic [7:0] din,
  input logic [7:0] cnt,
  input logic [7:0] shadow
);
{PREV}
    if (!rst_n)
      a_rst_cnt_zero: assert (cnt == 8'h00);

    if (rst_n && prev_rst_n && prev_en) begin
      a_cnt_inc:     assert (cnt == prev_cnt + 8'h01);
      a_shadow_din:  assert (shadow == prev_din);
    end

    c_cnt_nonzero: cover (rst_n && prev_rst_n && prev_en && cnt != 8'h00);
  end
endmodule
"""

PROP_BAD = f"""module tiny_tp01_02_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic       en,
  input logic [7:0] cnt
);
{PREV}
    if (rst_n && prev_rst_n && prev_en)
      a_bad_cnt: assert (cnt == prev_cnt + 8'h02);
  end
endmodule
"""

PROP_COVER_ONLY = """module tiny_tp01_03_formal_01 (
  input logic       clk,
  input logic       rst_n,
  input logic       en,
  input logic [7:0] cnt
);
  logic prev_rst_n = 1'b0;
  logic prev_en    = 1'b0;

  always @(posedge clk) begin
    prev_rst_n <= rst_n;
    prev_en    <= en;
    c_only: cover (rst_n && prev_rst_n && prev_en && cnt != 8'h00);
  end
endmodule
"""

TESTPLAN = """dut: tiny
version: 1
features:
  - id: F1
    name: counter
    desc: 计数与复位
    testpoints:
      - id: TP-tiny-01.01
        desc: 复位清零、计数递增、shadow 跟随 din
        priority: P0
        method: [formal]
        cases: [tiny_tp01_01_formal_01]
        coverage: []
        configs: all
        status: draft
      - id: TP-tiny-01.02
        desc: 故意写错的性质，期望报反例
        priority: P1
        method: [formal]
        cases: [tiny_tp01_02_formal_01]
        coverage: []
        configs: all
        status: draft
      - id: TP-tiny-01.03
        desc: 只有 cover 的性质
        priority: P2
        method: [formal]
        cases: [tiny_tp01_03_formal_01]
        coverage: []
        configs: all
        status: draft
"""

SETTINGS = """top: tiny_dut
defaults: {mode: bmc, depth: 12}
cases:
  tiny_tp01_02_formal_01: {expect: cex}
"""


def make_formal_repo(root: Path, settings: str = SETTINGS) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "dv.toml").write_text(
        '[project]\nname = "tiny_dv"\nduts = ["tiny"]\nsim = "vcs"\n'
        '\n[components]\nload = []\n'
        '\n[[design]]\nname = "tiny"\npath = "design"\n')
    d = root / "design"
    (d / "rtl").mkdir(parents=True, exist_ok=True)
    (d / "filelists").mkdir(parents=True, exist_ok=True)
    (d / "rtl" / "tiny_dut.sv").write_text(DUT_RTL)
    (d / "filelists" / "tiny.dv.f").write_text("rtl/tiny_dut.sv\n")
    (root / "formal").mkdir(exist_ok=True)
    (root / "formal" / "tiny.yaml").write_text(settings)
    (root / "testplan").mkdir(exist_ok=True)
    (root / "testplan" / "tiny_testplan.yaml").write_text(TESTPLAN)
    t = root / "tests" / "tiny" / "formal"
    t.mkdir(parents=True, exist_ok=True)
    (t / "tiny_tp01_01_formal_01.sv").write_text(PROP_OK)
    (t / "tiny_tp01_02_formal_01.sv").write_text(PROP_BAD)
    (t / "tiny_tp01_03_formal_01.sv").write_text(PROP_COVER_ONLY)
    return root


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"


class PlanTest(Tmp):
    def test_top_required(self):
        make_formal_repo(self.root, "defaults: {mode: bmc}\n")
        with self.assertRaises(FlowError) as e:
            plan.load_settings(self.root, DUT)
        self.assertIn("top", str(e.exception))

    def test_missing_settings_file(self):
        make_formal_repo(self.root)
        (self.root / "formal" / "tiny.yaml").unlink()
        with self.assertRaises(FlowError):
            plan.load_settings(self.root, DUT)

    def test_unknown_setting_key(self):
        make_formal_repo(self.root, "top: tiny_dut\nengines: [smtbmc]\n")
        with self.assertRaises(FlowError) as e:
            plan.load_settings(self.root, DUT)
        self.assertIn("未知键", str(e.exception))

    def test_unknown_case_key(self):
        make_formal_repo(self.root, "top: tiny_dut\ncases:\n  tiny_tp01_01_formal_01: {seed: 3}\n")
        with self.assertRaises(FlowError) as e:
            plan.load_settings(self.root, DUT)
        self.assertIn("未知键", str(e.exception))

    def test_case_name_must_be_formal(self):
        make_formal_repo(self.root, "top: tiny_dut\ncases:\n  tiny_tp01_01_dir_01: {depth: 5}\n")
        with self.assertRaises(FlowError) as e:
            plan.load_settings(self.root, DUT)
        self.assertIn("不是 formal case 名", str(e.exception))

    def test_expect_default_follows_mode(self):
        make_formal_repo(self.root)
        s = plan.load_settings(self.root, DUT)
        self.assertEqual(plan.case_settings(s, "tiny_tp01_01_formal_01", {})["expect"], "bounded_pass")
        self.assertEqual(plan.case_settings(s, "tiny_tp01_01_formal_01",
                                           {"mode": "prove"})["expect"], "proved")
        self.assertEqual(plan.case_settings(s, "tiny_tp01_01_formal_01",
                                           {"mode": "cover"})["expect"], "cover_reached")
        self.assertFalse(plan.case_settings(s, "tiny_tp01_01_formal_01", {})["expect_explicit"])

    def test_case_entry_and_cli_override(self):
        make_formal_repo(self.root)
        s = plan.load_settings(self.root, DUT)
        self.assertEqual(plan.case_settings(s, "tiny_tp01_02_formal_01", {})["expect"], "cex")
        self.assertTrue(plan.case_settings(s, "tiny_tp01_02_formal_01", {})["expect_explicit"])
        eff = plan.case_settings(s, "tiny_tp01_01_formal_01", {"mode": None, "depth": 30})
        self.assertEqual((eff["mode"], eff["depth"]), ("bmc", 30))

    def test_pdr_only_for_prove(self):
        make_formal_repo(self.root)
        s = plan.load_settings(self.root, DUT)
        self.assertEqual(plan.case_settings(s, "tiny_tp01_01_formal_01",
                                            {"mode": "prove", "engine": "pdr"})["engine"], "pdr")
        with self.assertRaises(FlowError):
            plan.case_settings(s, "tiny_tp01_01_formal_01", {"engine": "pdr"})

    def test_formal_cases_from_testplan(self):
        make_formal_repo(self.root)
        self.assertEqual(plan.formal_cases(self.root, DUT),
                         [("tiny_tp01_01_formal_01", "TP-tiny-01.01"),
                          ("tiny_tp01_02_formal_01", "TP-tiny-01.02"),
                          ("tiny_tp01_03_formal_01", "TP-tiny-01.03")])

    def test_formal_case_file_missing(self):
        make_formal_repo(self.root)
        (self.root / "tests/tiny/formal/tiny_tp01_01_formal_01.sv").unlink()
        with self.assertRaises(FlowError) as e:
            plan.formal_cases(self.root, DUT)
        self.assertIn("case file missing", str(e.exception))


class ElabTextTest(Tmp):
    def test_ident_escapes_array_element(self):
        self.assertEqual(elab.ident("clk"), "clk")
        self.assertEqual(elab.ident("mem[0]"), "\\mem[0] ")

    def test_read_opts(self):
        self.assertEqual(elab.read_opts({"FOO": "1", "BAR": ""}, ["/a"]),
                         " -DFOO=1 -DBAR -I/a")
        self.assertEqual(elab.read_opts({}, []), "")

    def test_design_sources_translation(self):
        make_formal_repo(self.root)
        fl = self.root / "design" / "filelists" / "tiny.dv.f"
        inc = self.root / "design" / "inc"
        inc.mkdir()
        fl.write_text("+incdir+inc\n+define+WIDTH=8\nrtl/tiny_dut.sv\n")
        src = elab.design_sources(self.root, [{"name": "tiny", "path": "design"}])
        self.assertEqual(src["files"], [str((self.root / "design/rtl/tiny_dut.sv").resolve())])
        self.assertEqual(src["incdirs"], [str(inc.resolve())])
        self.assertEqual(src["defines"], {"tiny": {"WIDTH": "8"}})

    def test_library_search_option_rejected(self):
        make_formal_repo(self.root)
        fl = self.root / "design" / "filelists" / "tiny.dv.f"
        (self.root / "design" / "lib.v").write_text("")
        for bad in ("-v lib.v", "-y ."):
            fl.write_text(bad + "\nrtl/tiny_dut.sv\n")
            with self.assertRaises(FlowError) as e:
                elab.design_sources(self.root, [{"name": "tiny", "path": "design"}])
            self.assertIn("不支持", str(e.exception))

    def test_unknown_filelist_option_rejected(self):
        make_formal_repo(self.root)
        fl = self.root / "design" / "filelists" / "tiny.dv.f"
        fl.write_text("-sv\nrtl/tiny_dut.sv\n")
        with self.assertRaises(FlowError) as e:
            elab.design_sources(self.root, [{"name": "tiny", "path": "design"}])
        self.assertIn("-sv", str(e.exception))

    def test_harness_connects_probe_on_both_instances(self):
        mapping = {
            "top": "tiny_dut", "case": "tiny_tp01_01_formal_01",
            "links": [{"name": "clk", "width": 1, "kind": "port"},
                      {"name": "cnt", "width": 8, "kind": "port"},
                      {"name": "mem[0]", "width": 8, "kind": "internal"}],
            "dut_ports": {"clk": {"direction": "input", "width": 1},
                          "cnt": {"direction": "output", "width": 8}},
        }
        text = elab.harness_text(mapping)
        self.assertEqual(text.count(".\\mem[0] "), 2, text)
        self.assertIn("wire [7:0] p_mem_0_;", text)
        self.assertIn(f"module {elab.HARNESS_TOP}", text)

    def test_harness_rejects_inout_port(self):
        mapping = {"top": "t", "case": "c", "links": [{"name": "clk", "width": 1, "kind": "port"}],
                   "dut_ports": {"clk": {"direction": "inout", "width": 1}}}
        with self.assertRaises(FlowError):
            elab.harness_text(mapping)


class SbyTextTest(unittest.TestCase):
    def test_engines(self):
        self.assertEqual(sby.engine_lines("bmc", "smtbmc"), (["smtbmc z3"], []))
        self.assertEqual(sby.engine_lines("cover", "smtbmc"), (["smtbmc z3"], []))
        self.assertEqual(sby.engine_lines("prove", "smtbmc"),
                         (["smtbmc z3", "smtbmc --induction z3"], []))
        self.assertEqual(sby.engine_lines("prove", "pdr"), (["abc pdr"], ["aigsmt z3"]))
        with self.assertRaises(FlowError):
            sby.engine_lines("bmc", "pdr")

    def test_script_order(self):
        src = {"files": ["/d/tiny_dut.sv"], "incdirs": ["/d/inc"]}
        lines = sby.script_lines("tiny_dut", src, {"W": "8"}, {"DEPTH": "4"},
                                 [Path("/t/prop.sv")], Path("/b/harness.sv"))
        self.assertIn("-DW=8", lines[0])
        self.assertIn("-I/d/inc", lines[0])
        self.assertIn("/d/tiny_dut.sv", lines[0])
        self.assertEqual(lines[1], "chparam -set DEPTH 4 tiny_dut")
        self.assertEqual(lines[2:5], ["hierarchy -top tiny_dut", "proc", "expose tiny_dut"])
        self.assertIn("/t/prop.sv /b/harness.sv", lines[5])
        self.assertEqual(lines[6:], [f"prep -top {elab.HARNESS_TOP}", "select -assert-any t:$check"])

    def test_sby_text_has_no_files_section(self):
        text = sby.sby_text(mode="prove", depth=12, timeout=600, multiclock=True,
                            engine="smtbmc", script=["read_verilog -formal -sv x.sv"])
        self.assertIn("mode prove", text)
        self.assertIn("depth 12", text)
        self.assertIn("timeout 600", text)
        self.assertIn("multiclock on", text)
        self.assertIn("smtbmc --induction z3", text)
        self.assertNotIn("[files]", text)


class SbyParseTest(Tmp):
    def parse(self, text, mode="bmc", timed_out=False):
        wd = self.root / "run"
        (wd / "engine_0").mkdir(parents=True, exist_ok=True)
        res = {"text": text, "rc": 0, "timed_out": timed_out, "seconds": 0.1}
        return sby.parse(res, mode, wd), wd

    def test_pass_maps_by_mode(self):
        for mode, want in (("bmc", "bounded_pass"), ("prove", "proved"), ("cover", "cover_reached")):
            got, _ = self.parse("DONE (PASS, rc=0)", mode)
            self.assertEqual(got["status"], want)

    def test_fail_is_cex(self):
        got, _ = self.parse("failed assertion u_prop.a_x at prop.sv:12 step 3\nDONE (FAIL, rc=2)")
        self.assertEqual(got["status"], "cex")
        self.assertEqual(got["failed"], [{"label": "u_prop.a_x", "src": "prop.sv:12", "step": 3}])

    def test_unreached_cover(self):
        got, _ = self.parse(
            "## 0:00:00 Unreached cover statement at dvstack_formal_top.u_prop: c_x (c_x)\n"
            "unreached cover statements:\n"
            "  dvstack_formal_top.u_prop.c_x at prop.sv:9.5-9.40\n"
            "DONE (FAIL, rc=2)", "cover")
        self.assertEqual(got["status"], "cover_unreached")
        self.assertEqual(got["unreached"], [
            {"src": "dvstack_formal_top.u_prop", "label": "c_x"},
            {"src": "prop.sv:9.5-9.40", "label": "dvstack_formal_top.u_prop.c_x"},
        ])

    def test_reached_cover(self):
        got, _ = self.parse("reached cover statement u_prop.c_x at prop.sv:9 step 2\nDONE (PASS, rc=0)",
                            "cover")
        self.assertEqual(got["reached"], [{"label": "u_prop.c_x", "src": "prop.sv:9", "step": 2}])

    def test_unknown_and_timeout(self):
        self.assertEqual(self.parse("DONE (UNKNOWN, rc=4)")[0]["status"], "unknown")
        self.assertEqual(self.parse("DONE (TIMEOUT, rc=8)")[0]["status"], "timeout")
        self.assertEqual(self.parse("no done line", timed_out=True)[0]["status"], "timeout")

    def test_zero_assert_guard_reason(self):
        got, _ = self.parse(
            "ERROR: Assertion failed: selection is empty: t:$check\nDONE (ERROR, rc=16)")
        self.assertEqual(got["status"], "error")
        self.assertIn("零断言守卫", got["reason"])

    def test_traces_from_summary_line(self):
        got, wd = self.parse("counterexample trace: engine_0/trace.vcd\nDONE (FAIL, rc=2)")
        (wd / "engine_0" / "trace.vcd").write_text("")
        got, _ = self.parse("counterexample trace: engine_0/trace.vcd\nDONE (FAIL, rc=2)")
        self.assertEqual([Path(t).name for t in got["traces"]], ["trace.vcd"])


TOOLS = all(shutil.which(t) for t in ("sby", "yosys", "z3"))


@unittest.skipUnless(TOOLS, "sby / yosys / z3 not installed")
class FormalRunTest(Tmp):
    def setUp(self):
        super().setUp()
        make_formal_repo(self.root)
        self.project = load_project(self.root)
        self.log: list[str] = []

    def run_formal(self, case, **kw):
        return run_formal(self.root, self.project, dut=DUT, config="default",
                          cases=(case,), out=self.log.append, **kw)

    def result(self, summary):
        return summary["results"][0]

    def test_bmc_bounded_pass(self):
        r = self.result(self.run_formal("tiny_tp01_01_formal_01"))
        self.assertEqual((r["status"], r["verdict"]), ("bounded_pass", "ok"), r["reason"])
        self.assertFalse(r["expect_explicit"])
        self.assertEqual(len(r["asserts"]), 3)
        self.assertEqual(len(r["covers"]), 1)

    def test_prove(self):
        r = self.result(self.run_formal("tiny_tp01_01_formal_01", overrides={"mode": "prove"}))
        self.assertEqual((r["status"], r["verdict"]), ("proved", "ok"), r["reason"])
        log = (self.root / r["log"]).read_text()
        self.assertIn("smtbmc --induction z3", log)

    def test_cover(self):
        r = self.result(self.run_formal("tiny_tp01_01_formal_01", overrides={"mode": "cover"}))
        self.assertEqual((r["status"], r["verdict"]), ("cover_reached", "ok"), r["reason"])
        self.assertTrue(r["reached"])

    def test_negative_case_expects_cex(self):
        r = self.result(self.run_formal("tiny_tp01_02_formal_01"))
        self.assertEqual((r["status"], r["expect"], r["verdict"]), ("cex", "cex", "ok"))
        self.assertTrue(r["expect_explicit"])
        self.assertTrue(r["traces"])
        self.assertTrue(all(Path(self.root / t).is_file() for t in r["traces"]))

    def test_zero_assert_guard(self):
        r = self.result(self.run_formal("tiny_tp01_03_formal_01"))
        self.assertEqual((r["status"], r["verdict"]), ("error", "bad"))
        self.assertIn("没有 assert", r["reason"])

    def test_cover_only_case_runs_in_cover_mode(self):
        r = self.result(self.run_formal("tiny_tp01_03_formal_01", overrides={"mode": "cover"}))
        self.assertEqual((r["status"], r["verdict"]), ("cover_reached", "ok"), r["reason"])

    def test_unknown_port_is_hard_error(self):
        p = self.root / "tests/tiny/formal/tiny_tp01_01_formal_01.sv"
        p.write_text(p.read_text().replace("input logic [7:0] shadow", "input logic [7:0] nope"))
        r = self.result(self.run_formal("tiny_tp01_01_formal_01"))
        self.assertEqual(r["status"], "error")
        self.assertIn("既不是端口也不是内部信号", r["reason"])

    def test_width_mismatch_is_hard_error(self):
        p = self.root / "tests/tiny/formal/tiny_tp01_01_formal_01.sv"
        p.write_text(p.read_text().replace("input logic [7:0] shadow", "input logic [3:0] shadow"))
        r = self.result(self.run_formal("tiny_tp01_01_formal_01"))
        self.assertEqual(r["status"], "error")
        self.assertIn("位宽", r["reason"])

    def test_output_port_in_property_rejected(self):
        p = self.root / "tests/tiny/formal/tiny_tp01_01_formal_01.sv"
        p.write_text(p.read_text().replace("input logic [7:0] cnt", "output logic [7:0] cnt"))
        r = self.result(self.run_formal("tiny_tp01_01_formal_01"))
        self.assertEqual(r["status"], "error")
        self.assertIn("只允许 input 端口", r["reason"])

    def test_define_conflict_is_flow_error(self):
        fl = self.root / "design" / "filelists" / "tiny.dv.f"
        fl.write_text("+define+MODE=1\nrtl/tiny_dut.sv\n")
        cfg = self.root / "tb" / "tiny" / "configs"
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "default.yaml").write_text("name: default\ndefines: {MODE: 2}\n")
        with self.assertRaises(FlowError) as e:
            self.run_formal("tiny_tp01_01_formal_01")
        self.assertIn("define 冲突", str(e.exception))

    def test_param_chain_reaches_elaboration(self):
        cfg = self.root / "tb" / "tiny" / "configs"
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / "default.yaml").write_text("name: default\nparams: {W: 4}\n")
        r = self.result(self.run_formal("tiny_tp01_01_formal_01"))
        self.assertEqual(r["status"], "error")
        self.assertIn("位宽", r["reason"])
        elab_ys = (self.root / "build/tiny/default/formal/tiny_tp01_01_formal_01/elab.ys").read_text()
        self.assertIn("chparam -set W 4 tiny_dut", elab_ys)

    def test_artifacts_and_history(self):
        summary = self.run_formal("tiny_tp01_01_formal_01")
        rd = self.root / summary["run_dir"]
        self.assertTrue((rd / "summary.json").is_file())
        self.assertTrue((rd / "report.md").is_file())
        self.assertTrue((self.root / "formal/results/history.jsonl").is_file())
        self.assertTrue((self.root / summary["results"][0]["harness"]).is_file())

    def test_list_only(self):
        summary = run_formal(self.root, self.project, dut=DUT, config="default",
                             list_only=True, out=self.log.append)
        self.assertTrue(summary["list_only"])
        self.assertEqual(len(summary["cases"]), 3)
        self.assertTrue(any("tiny_tp01_02_formal_01" in line and "expect=cex" in line
                            for line in self.log), self.log)

    def test_unknown_case_rejected(self):
        with self.assertRaises(FlowError):
            self.run_formal("tiny_tp09_09_formal_01")

    def test_no_formal_case_in_testplan(self):
        (self.root / "testplan" / "tiny_testplan.yaml").write_text(
            "dut: tiny\nfeatures:\n  - id: F1\n    name: n\n"
            "    testpoints:\n      - id: TP-tiny-01.01\n        method: [dir]\n"
            "        cases: []\n")
        summary = run_formal(self.root, self.project, dut=DUT, config="default",
                             out=self.log.append)
        self.assertEqual(summary, {"list_only": True, "cases": []})
        self.assertTrue(any("没有 formal case" in line for line in self.log), self.log)
