import hashlib
import io
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

import yaml

from . import FlowError
from .config import LOCK_NAME, PKG_DIR, design_filelist
from .toolchain import load_toolchain


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def _git(args: list[str], cwd: Path | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise FlowError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def _download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=180) as resp:
        return resp.read()


def _extract(data: bytes, dst: Path, only: str | None = None) -> None:
    """逐成员写出，不走 extractall；only 给定时只取顶层该目录下的内容。"""
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        for m in tf:
            parts = m.name.split("/")[1:]
            if not parts or (only and parts[0] != only):
                continue
            target = dst.joinpath(*parts)
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif m.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tf.extractfile(m).read())


def fetch_uvm(root: Path, project: dict) -> dict | None:
    if project.get("project", {}).get("sim") != "verilator":
        return None
    entry = (load_toolchain().get("simulators", {}).get("verilator") or {}).get("uvm")
    if not entry:
        raise FlowError("toolchain.yaml simulators.verilator.uvm is not configured")
    dst = root / ".tools" / "verilator-uvm"
    verify = entry.get("verify") or {}
    marker = dst / verify.get("file", "src/uvm_pkg.sv")
    if marker.is_file() and (not verify or sha256_file(marker) == verify["sha256"]):
        return {"url": entry["url"], "path": ".tools/verilator-uvm"}
    print(f"fetching UVM source: {entry['url']}")
    _extract(_download(entry["url"]), dst, only="src")
    if verify and sha256_file(marker) != verify["sha256"]:
        raise FlowError(f"UVM source sha256 mismatch for {marker}; remove {dst} and retry")
    return {"url": entry["url"], "path": ".tools/verilator-uvm"}


def load_components() -> dict:
    data = yaml.safe_load((PKG_DIR / "components.yaml").read_text()) or {}
    return {c["name"]: c for c in data.get("components", [])}


def fetch_components(root: Path, project: dict) -> list[dict]:
    reg = load_components()
    out = []
    for name in project.get("components", {}).get("load", []) or []:
        entry = reg.get(name)
        if entry is None:
            raise FlowError(f"component {name} is not registered in components.yaml")
        kind = entry.get("kind")
        if kind == "vip":
            fl = PKG_DIR / entry.get("filelist", "")
            if not fl.is_file():
                raise FlowError(f"vip component {name}: filelist not found in package ({fl})")
            out.append({"name": name, "kind": kind, "version": entry.get("version", "TBD"),
                        "path": str(fl.parent.relative_to(PKG_DIR)), "filelist": fl.name})
            continue
        if kind != "lib":
            raise FlowError(f"component {name}: unknown kind {kind!r}")
        src, want = entry.get("source", "TBD"), entry.get("sha256", "TBD")
        if src == "TBD":
            raise FlowError(f"component {name}: source is not configured in components.yaml")
        dst = root / ".dv" / "components" / name
        if not dst.exists():
            if src.startswith(("http://", "https://")):
                data = _download(src)
                if want != "TBD" and hashlib.sha256(data).hexdigest() != want:
                    raise FlowError(f"component {name}: sha256 mismatch for {src}")
                _extract(data, dst)
            else:
                shutil.copytree(Path(src).expanduser(), dst)
        filelist = entry.get("filelist", "")
        if not (dst / filelist).is_file():
            raise FlowError(f"component {name}: filelist {filelist!r} not found in {dst}")
        out.append({"name": name, "kind": kind, "version": entry.get("version", "TBD"),
                    "path": f".dv/components/{name}", "filelist": filelist, "sha256": want})
    return out


def _resolve_design(root: Path, entry: dict) -> tuple[dict, Path]:
    name = entry.get("name")
    if not name:
        raise FlowError("[[design]] entry without name")
    if entry.get("path"):
        d = (root / entry["path"]).resolve()
        if not d.is_dir():
            raise FlowError(f"design {name}: path {entry['path']} is not a directory")
        if not design_filelist(d, name).is_file():
            raise FlowError(f"design {name}: {design_filelist(d, name)} not found")
        rel = entry["path"] if not Path(entry["path"]).is_absolute() else str(d)
        return {"name": name, "local": True, "path": rel}, d
    url, ref = entry.get("url"), entry.get("ref")
    if not url or not ref:
        raise FlowError(f"design {name}: url and ref are required (or use path)")
    if "TBD" in (url, ref):
        raise FlowError(f"design {name}: fill in url/ref in dv.toml, "
                        f"or point path at a local directory containing filelists/{name}.dv.f")
    d = root / ".dv" / "designs" / name
    if not (d / ".git").exists():
        print(f"cloning design {name} from {url}")
        d.parent.mkdir(parents=True, exist_ok=True)
        _git(["clone", url, str(d)])
    _git(["checkout", "--detach", ref], cwd=d)
    commit = _git(["rev-parse", "HEAD"], cwd=d)
    return {"name": name, "url": url, "ref": ref, "commit": commit,
            "path": f".dv/designs/{name}"}, d


def resolve_designs(root: Path, project: dict) -> list[dict]:
    tops = project.get("design") or []
    if not tops:
        raise FlowError("dv.toml has no [[design]] entry")
    seen: dict[str, dict] = {}
    order: list[dict] = []

    def visit(entry: dict) -> None:
        name = entry.get("name")
        prev = seen.get(name)
        if prev is not None:
            if not prev.get("local") and (prev["url"] != entry.get("url") or prev["ref"] != entry.get("ref")):
                raise FlowError(
                    f"design {name} declared with conflicting url/ref: "
                    f"{prev['url']}@{prev['ref']} vs {entry.get('url')}@{entry.get('ref')}"
                )
            return
        rec, d = _resolve_design(root, entry)
        seen[name] = rec
        deps_file = d / "deps.yaml"
        if deps_file.is_file():
            deps = (yaml.safe_load(deps_file.read_text()) or {}).get("deps") or []
            for dep in deps:
                visit(dep)
        order.append(rec)

    for top in tops:
        visit(top)
    return order


def _q(v) -> str:
    return '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_lock(root: Path, uvm: dict | None, components: list[dict], designs: list[dict]) -> Path:
    lines: list[str] = []
    if uvm:
        lines += ["[uvm]", f"url = {_q(uvm['url'])}", f"path = {_q(uvm['path'])}", ""]
    for c in components:
        lines += ["[[component]]", f"name = {_q(c['name'])}", f"kind = {_q(c['kind'])}",
                  f"version = {_q(c['version'])}", f"path = {_q(c['path'])}",
                  f"filelist = {_q(c['filelist'])}"]
        if c.get("sha256"):
            lines.append(f"sha256 = {_q(c['sha256'])}")
        lines.append("")
    for d in designs:
        lines += ["[[design]]", f"name = {_q(d['name'])}"]
        if d.get("local"):
            lines += ["local = true", f"path = {_q(d['path'])}"]
        else:
            lines += [f"url = {_q(d['url'])}", f"ref = {_q(d['ref'])}",
                      f"commit = {_q(d['commit'])}", f"path = {_q(d['path'])}"]
        lines.append("")
    path = root / LOCK_NAME
    path.write_text("\n".join(lines))
    return path


def sync(root: Path, project: dict) -> dict:
    uvm = fetch_uvm(root, project)
    components = fetch_components(root, project)
    designs = resolve_designs(root, project)
    write_lock(root, uvm, components, designs)
    print(f"sync: {len(components)} component(s), {len(designs)} design(s) -> {LOCK_NAME}")
    return {"uvm": uvm, "components": components, "designs": designs}
