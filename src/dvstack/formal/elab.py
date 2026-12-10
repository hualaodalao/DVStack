import json
import re
import shlex
import subprocess
from pathlib import Path

from ..flow import FlowError
from ..flow.config import design_filelist, plusarg_value
from ..flow.filelist import rewrite_filelist

HARNESS_TOP = "dvstack_formal_top"
SIMPLE_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
FLAVOR_BY_TYPE = {"$assert": "assert", "$assume": "assume", "$cover": "cover",
                  "$live": "live", "$fair": "fair"}


def ident(name: str) -> str:
    """非简单标识符（数组元素等）写成 SV 转义标识符。"""
    return name if SIMPLE_ID.match(name) else "\\" + name + " "


def read_opts(defines: dict, incdirs: list[str]) -> str:
    parts = [f"-D{k}={v}" if v != "" else f"-D{k}" for k, v in defines.items()]
    parts += [f"-I{d}" for d in incdirs]
    return (" " + " ".join(parts)) if parts else ""


def design_sources(root: Path, designs: list[dict]) -> dict:
    """design filelist → formal 可用的文件/incdir/define；库搜索与未知选项直接报错。"""
    files: list[str] = []
    incdirs: list[str] = []
    repos: dict[str, dict] = {}
    for d in designs:
        base = root / d["path"]
        fl = design_filelist(base, d["name"])
        if not fl.is_file():
            raise FlowError(f"design {d['name']}: {fl} not found; run `dv sync`")
        lines, _ = rewrite_filelist(fl, base)
        defines: dict[str, str] = {}
        for line in lines:
            for tok in shlex.split(line):
                if tok.startswith("+incdir+"):
                    incdirs.append(tok[len("+incdir+"):])
                elif tok.startswith(("+define+", "-define")):
                    spec = tok[len("+define+"):] if tok.startswith("+define+") else tok[len("-define"):]
                    name, _, value = spec.partition("=")
                    defines[name.strip()] = value.strip()
                elif tok in ("-v", "-y"):
                    raise FlowError(f"design {d['name']}: {tok} 在 formal 下不支持"
                                    f"（yosys 没有库搜索等价）；请把需要的模块写进 filelist")
                elif tok.startswith(("-", "+")):
                    raise FlowError(f"design {d['name']}: filelist 选项 {tok} 在 formal 下不支持")
                else:
                    files.append(tok)
        repos[d["name"]] = defines
    return {"files": files, "incdirs": sorted(set(incdirs)), "defines": repos}


def precheck(work_dir: Path, top: str, src: dict, defines: dict, params: dict,
             prop_files: list[Path]) -> dict:
    """跑一次不求解的 yosys elaborate，拿到端口/内部信号/断言清单。"""
    work_dir.mkdir(parents=True, exist_ok=True)
    script = work_dir / "elab.ys"
    elab_json = work_dir / "elab.json"
    log = work_dir / "elab.log"
    lines = ["read_verilog -formal -sv" + read_opts(defines, src["incdirs"])
             + " " + " ".join(src["files"])]
    for name, value in params.items():
        lines.append(f"chparam -set {name} {plusarg_value(value)} {top}")
    lines.append("read_verilog -formal -sv " + " ".join(str(p) for p in prop_files))
    lines.append("proc")
    lines.append(f"write_json {elab_json}")
    script.write_text("\n".join(lines) + "\n")
    if elab_json.is_file():
        elab_json.unlink()
    r = subprocess.run(["yosys", "-ql", str(log), "-s", str(script)],
                       capture_output=True, text=True, cwd=work_dir)
    if r.returncode != 0 or not elab_json.is_file():
        detail = (log.read_text(errors="replace") if log.is_file() else r.stdout or r.stderr)
        raise FlowError("yosys 预检失败:\n" + "\n".join(detail.strip().splitlines()[-15:]))
    return json.loads(elab_json.read_text())


def _src_of(mod: dict) -> str:
    return str((mod.get("attributes") or {}).get("src", ""))


def map_property(elab: dict, top: str, case: str, prop_files: list[Path]) -> dict:
    modules = elab.get("modules") or {}
    if top not in modules:
        raise FlowError(f"DUT 顶层模块 {top} 不在 design 里；elaborate 到 {sorted(modules)}")
    if case not in modules:
        raise FlowError(f"property 文件必须声明模块 {case}；elaborate 到 {sorted(modules)}")
    names = {p.name for p in prop_files}
    extra = sorted(m for m, d in modules.items()
                   if m != case and _src_of(d).split(":")[0] in names)
    if extra:
        raise FlowError(f"property 文件只能声明模块 {case}，还声明了 {extra}")
    dut, prop = modules[top], modules[case]
    dut_ports = dut.get("ports") or {}
    nets = {n: v for n, v in (dut.get("netnames") or {}).items() if not v.get("hide_name")}
    links = []
    for name, p in (prop.get("ports") or {}).items():
        direction = p.get("direction")
        if direction != "input":
            raise FlowError(f"{case}: 端口 {name} 方向是 {direction}；property 模块只允许 input 端口")
        width = len(p.get("bits") or [])
        if name in dut_ports:
            kind, target = "port", len(dut_ports[name].get("bits") or [])
        elif name in nets:
            kind, target = "internal", len(nets[name].get("bits") or [])
        else:
            raise FlowError(f"{case}: 端口 {name} 在 DUT {top} 里既不是端口也不是内部信号"
                            f"（数组元素写转义标识符，如 \\mem[0] ）")
        if target != width:
            raise FlowError(f"{case}: 端口 {name} 位宽 {width} 与 DUT {top} 的 {target} 不一致")
        links.append({"name": name, "width": width, "kind": kind})
    if not links:
        raise FlowError(f"{case}: property 模块没有端口；至少要接时钟与被断言的信号")
    return {
        "top": top, "case": case, "links": links,
        "dut_ports": {n: {"direction": v.get("direction"), "width": len(v.get("bits") or [])}
                      for n, v in dut_ports.items()},
    }


def check_inventory(elab: dict, case: str) -> dict:
    mod = (elab.get("modules") or {}).get(case) or {}
    out: dict[str, list[dict]] = {"assert": [], "assume": [], "cover": [], "other": []}
    for label, cell in (mod.get("cells") or {}).items():
        ctype = cell.get("type", "")
        flavor = (cell.get("parameters") or {}).get("FLAVOR") or FLAVOR_BY_TYPE.get(ctype)
        if ctype != "$check" and flavor is None:
            continue
        rec = {"label": label, "src": str((cell.get("attributes") or {}).get("src", ""))}
        out.setdefault(flavor or "other", []).append(rec)
    return out


def _wire_name(name: str, used: set[str]) -> str:
    base = "p_" + re.sub(r"[^A-Za-z0-9_]", "_", name)
    cand, n = base, 1
    while cand in used:
        n += 1
        cand = f"{base}_{n}"
    used.add(cand)
    return cand


def harness_text(mapping: dict) -> str:
    top, case, links = mapping["top"], mapping["case"], mapping["links"]
    dut_ports = mapping["dut_ports"]
    for name, p in dut_ports.items():
        if p["direction"] not in ("input", "output"):
            raise FlowError(f"{top}: 端口 {name} 方向 {p['direction']} 在 formal harness 下不支持")
    used: set[str] = set()
    probes = {l["name"]: _wire_name(l["name"], used) for l in links if l["kind"] == "internal"}

    decls = []
    for name, p in dut_ports.items():
        rng = f"[{p['width'] - 1}:0] " if p["width"] > 1 else ""
        decls.append(f"  {p['direction']} logic {rng}{ident(name)}")
    lines = ["// 由 dv formal 生成，不要手改。", f"module {HARNESS_TOP} ("]
    lines.append(",\n".join(decls))
    lines.append(");")
    for name, wire in probes.items():
        width = next(l["width"] for l in links if l["name"] == name)
        rng = f"[{width - 1}:0] " if width > 1 else ""
        lines.append(f"  wire {rng}{wire};")
    lines.append("")
    lines.append(f"  {ident(top)} u_dut (")
    dut_conns = [f"    .{ident(name)} ({ident(name)})" for name in dut_ports]
    dut_conns += [f"    .{ident(name)} ({wire})" for name, wire in probes.items()]
    lines.append(",\n".join(dut_conns))
    lines.append("  );")
    lines.append("")
    lines.append(f"  {ident(case)} u_prop (")
    lines.append(",\n".join(
        f"    .{ident(l['name'])} ({probes.get(l['name'], ident(l['name']))})" for l in links))
    lines.append("  );")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"
