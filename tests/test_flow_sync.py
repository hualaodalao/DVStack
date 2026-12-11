import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from dvstack.flow import FlowError
from dvstack.flow.config import load_lock, load_project
from dvstack.flow.sync import sync
from flowutil import make_repo


def git(args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


def make_design_repo(path: Path, name: str, tag: str = "v1", deps: str | None = None) -> Path:
    (path / "filelists").mkdir(parents=True)
    (path / "rtl").mkdir()
    (path / "rtl" / f"{name}.sv").write_text(f"module {name}; endmodule\n")
    (path / "filelists" / f"{name}.dv.f").write_text(f"rtl/{name}.sv\n")
    if deps:
        (path / "deps.yaml").write_text(deps)
    git(["init", "-q"], path)
    git(["add", "-A"], path)
    git(["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init"], path)
    git(["tag", tag], path)
    return path


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = make_repo(self.base / "repo", sim="vcs", design=False)

    def write_toml(self, design_block: str):
        (self.root / "dv.toml").write_text(
            '[project]\nname = "demo_dv"\nduts = ["demo"]\nsim = "vcs"\n'
            '\n[components]\nload = []\n' + design_block)

    def test_local_path_design(self):
        make_design_repo(self.root / "design", "demo")
        self.write_toml('\n[[design]]\nname = "demo"\npath = "design"\n')
        sync(self.root, load_project(self.root))
        lock = load_lock(self.root)
        self.assertTrue(lock["design"][0]["local"])
        self.assertEqual(lock["design"][0]["path"], "design")
        self.assertNotIn("uvm", lock)

    def test_url_design_with_deps(self):
        dep = make_design_repo(self.base / "common", "common")
        top = make_design_repo(self.base / "demo_src", "demo",
                               deps=f'deps:\n  - name: common\n    url: "{dep}"\n    ref: "v1"\n')
        self.write_toml(f'\n[[design]]\nname = "demo"\nurl = "{top}"\nref = "v1"\n')
        sync(self.root, load_project(self.root))
        lock = load_lock(self.root)
        self.assertEqual([d["name"] for d in lock["design"]], ["common", "demo"])
        self.assertTrue((self.root / ".dv" / "designs" / "demo" / "filelists" / "demo.dv.f").is_file())
        self.assertEqual(len(lock["design"][0]["commit"]), 40)

    def test_conflicting_ref_rejected(self):
        dep = make_design_repo(self.base / "common", "common")
        top = make_design_repo(self.base / "demo_src", "demo",
                               deps=f'deps:\n  - name: common\n    url: "{dep}"\n    ref: "v1"\n')
        self.write_toml(
            f'\n[[design]]\nname = "demo"\nurl = "{top}"\nref = "v1"\n'
            f'\n[[design]]\nname = "common"\nurl = "{dep}"\nref = "v2"\n')
        with self.assertRaises(FlowError):
            sync(self.root, load_project(self.root))

    def test_missing_design_entry(self):
        self.write_toml("")
        with self.assertRaises(FlowError):
            sync(self.root, load_project(self.root))

    def test_tbd_design_url(self):
        self.write_toml('\n[[design]]\nname = "demo"\nurl = "TBD"\nref = "TBD"\n')
        with self.assertRaises(FlowError) as ctx:
            sync(self.root, load_project(self.root))
        self.assertIn("dv.toml", str(ctx.exception))

    def test_unknown_component(self):
        make_design_repo(self.root / "design", "demo")
        self.write_toml('\n[[design]]\nname = "demo"\npath = "design"\n')
        (self.root / "dv.toml").write_text(
            (self.root / "dv.toml").read_text().replace("load = []", 'load = ["vip.nope"]'))
        with self.assertRaises(FlowError):
            sync(self.root, load_project(self.root))

    def write_toml_with_load(self, load: str):
        make_design_repo(self.root / "design", "demo")
        (self.root / "dv.toml").write_text(
            '[project]\nname = "demo_dv"\nduts = ["demo"]\nsim = "vcs"\n'
            f'\n[components]\nload = [{load}]\n'
            '\n[[design]]\nname = "demo"\npath = "design"\n')

    def test_vip_component_in_lock(self):
        self.write_toml_with_load('"vip.apb", "vip.axi"')
        sync(self.root, load_project(self.root))
        comps = load_lock(self.root)["component"]
        self.assertEqual([c["name"] for c in comps], ["vip.apb", "vip.axi"])
        self.assertEqual(comps[0]["kind"], "vip")
        self.assertEqual(comps[0]["version"], "0.1.0")
        self.assertEqual(comps[0]["path"], "hdl/vip/apb")
        self.assertEqual(comps[0]["filelist"], "apb.f")
        self.assertEqual(comps[1]["path"], "hdl/vip/axi")
        self.assertEqual(comps[1]["filelist"], "axi.f")
        for c in comps:
            self.assertNotIn("sha256", c)
        self.assertFalse((self.root / ".dv" / "components").exists())

    def test_vip_filelist_missing_in_package(self):
        self.write_toml_with_load('"vip.ghost"')
        ghost = {"vip.ghost": {"kind": "vip", "version": "0.1.0",
                               "filelist": "hdl/vip/ghost/ghost.f"}}
        with mock.patch("dvstack.flow.sync.load_components", return_value=ghost):
            with self.assertRaises(FlowError) as ctx:
                sync(self.root, load_project(self.root))
        self.assertIn("filelist not found in package", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
