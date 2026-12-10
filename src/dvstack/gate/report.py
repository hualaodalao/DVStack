"""dv gate 的 report.md。"""
GATE_TITLE = {"regress": "回归", "coverage": "覆盖率", "formal": "形式化", "review": "评审"}


def _cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(head: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in rows]
    return out


def _source_row(name: str, g: dict) -> list:
    src = g.get("source")
    if not src:
        return [GATE_TITLE.get(name, name), "—", "—", "无数据源"]
    if name == "review":
        return [GATE_TITLE[name], "—", src.get("testplan", "—"),
                f"{src.get('testpoints', 0)} 个 testpoint"]
    note = []
    if src.get("stale"):
        note.append("testlist 已陈旧")
    if src.get("configs"):
        note.append("config " + ", ".join(str(c) for c in src["configs"]))
    return [GATE_TITLE.get(name, name), src.get("run_id", "—"), src.get("run_dir", "—"),
            "；".join(note) or "—"]


def render_report(summary: dict) -> str:
    gates = summary["gates"]
    tp = summary["testplan"]
    lines = [f"# {summary['run_id']}", ""]
    lines.append(f"结论：**{summary['verdict'].upper()}**（dut={summary['dut']} "
                 f"tier={summary['tier']}，{summary['started_at']}，"
                 f"dvstack {summary['dvstack_version']}）")
    lines.append("")
    lines.append(f"- testplan：`{tp['path']}`（sha256 {tp['sha256'][:12]}），"
                 f"{tp['testpoints']} 个 testpoint")
    lines.append(f"- signoff 配置：{summary['settings'] or '未配置（缺省 tier=nightly，四项门禁全开）'}")
    lines.append("- 门禁：" + "，".join(f"{n}={g['status']}" for n, g in gates.items())
                 + (f"；未启用 {', '.join(summary['gates_disabled'])}"
                    if summary["gates_disabled"] else ""))
    lines.append("")
    lines.append("## 数据来源")
    lines.append("")
    lines += _table(["门禁", "run_id", "路径", "备注"],
                    [_source_row(n, g) for n, g in gates.items()])
    lines.append("")
    lines.append("## 不达标项")
    lines.append("")
    if not any(g["items"] for g in gates.values()):
        lines.append("无不达标项。")
        lines.append("")
    for name, g in gates.items():
        if not g["items"]:
            continue
        lines.append(f"### {GATE_TITLE.get(name, name)}（{g['status']}）")
        lines.append("")
        if g.get("note"):
            lines.append(g["note"])
            lines.append("")
        lines += _table(["项", "类型", "说明", "waiver"],
                        [[it["item"], it["kind"], it["detail"],
                          (f"{it['waiver']}（已过期）" if it["waiver_expired"] else it["waiver"]) or "—"]
                         for it in g["items"]])
        lines.append("")
    lines.append("## waiver")
    lines.append("")
    if not summary["waivers"]:
        lines.append("无。")
    else:
        rows = []
        for w in summary["waivers"]:
            state = "已过期" if w["expired"] else "生效"
            state += "、已使用" if w["used"] else "、未使用"
            rows.append([w["id"], w["gate"], w["item"], w["owner"], w["approved_by"],
                         w["expires"], state, w["reason"]])
        lines += _table(["id", "gate", "item", "owner", "approved_by", "expires", "状态", "理由"],
                        rows)
    lines.append("")
    lines.append("## warnings")
    lines.append("")
    lines += [f"- {w}" for w in summary["warnings"]] or ["无。"]
    lines.append("")
    return "\n".join(lines)
