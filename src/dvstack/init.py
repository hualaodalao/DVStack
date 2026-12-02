from string import Template
from pathlib import Path
import sys

import yaml
from importlib.resources import files


LAYOUT = "templates/project/layout.yaml"


def _read_layout():
    data = yaml.safe_load(files("dvstack").joinpath(LAYOUT).read_text())
    return data["dirs"], data["files"]


def _render(src: str, dest: Path, mapping: dict, overwrite: bool = False):
    text = files("dvstack").joinpath(src).read_text()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not overwrite:
        print(f"skip existing {dest}")
        return
    dest.write_text(Template(text).substitute(mapping))


def init_project(path: str, dut: str, project: str | None = None) -> int:
    root = Path(path)
    if (root / "dv.toml").exists():
        print(f"error: {root / 'dv.toml'} already exists, refusing to overwrite", file=sys.stderr)
        return 1
    project = project or root.name
    root.mkdir(parents=True, exist_ok=True)

    dirs, layout_files = _read_layout()
    for d in dirs:
        (root / d.replace("DUTNAME", dut)).mkdir(parents=True, exist_ok=True)
    mapping = {"project": project, "dut": dut, "DUT": dut.upper()}
    for f in layout_files:
        _render(f["src"], root / f["dest"].replace("DUTNAME", dut), mapping)

    print(f"initialized {root} (project={project}, dut={dut})")
    return 0
