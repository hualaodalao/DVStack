"""Verilator coverage .dat 的解析、路径归一化、合并与回写。

行格式：`C '<payload>' <count>`；payload 内字段用 \\x01 分隔、键值用 \\x02 分隔，
`#` 开头是注释（首行 `# SystemC::Coverage-3`）。dv 自己解析而不依赖
`verilator_coverage` 的文本报告，因为后者不能按文件过滤，而签核必须把 UVM 源排除。
"""
from dataclasses import dataclass
from pathlib import Path

FIELD_SEP = "\x01"
KV_SEP = "\x02"
HEADER = "# SystemC::Coverage-3"
CODE_TYPES = ("line", "toggle", "branch", "expr")
FUNCTIONAL_TYPES = ("covergroup", "user")


@dataclass(frozen=True)
class Point:
    fields: tuple[tuple[str, str], ...]
    count: int

    @property
    def key(self) -> tuple[tuple[str, str], ...]:
        """字段顺序不参与身份：不同 run 的同一份点顺序一致，但排序后更稳。"""
        return tuple(sorted(self.fields))

    def get(self, name: str, default: str = "") -> str:
        for k, v in self.fields:
            if k == name:
                return v
        return default

    def replace(self, **updates: str) -> "Point":
        out, seen = [], set()
        for k, v in self.fields:
            if k in updates:
                out.append((k, updates[k]))
                seen.add(k)
            else:
                out.append((k, v))
        out += [(k, v) for k, v in updates.items() if k not in seen]
        return Point(tuple(out), self.count)


def parse_payload(payload: str) -> tuple[tuple[str, str], ...]:
    out = []
    for chunk in payload.split(FIELD_SEP):
        if not chunk:
            continue
        k, _, v = chunk.partition(KV_SEP)
        out.append((k, v))
    return tuple(out)


def parse_text(text: str) -> list[Point]:
    points = []
    for line in text.splitlines():
        if not line.startswith("C '"):
            continue
        end = line.rfind("'")
        if end < 3:
            continue
        try:
            count = int(line[end + 1:].strip())
        except ValueError:
            continue
        points.append(Point(parse_payload(line[3:end]), count))
    return points


def read_dat(path: Path) -> list[Point]:
    return parse_text(Path(path).read_text(errors="replace"))


def write_dat(points: list[Point], path: Path) -> Path:
    lines = [HEADER]
    for p in points:
        # Verilator 的 payload 每个字段前都带分隔符（含第一个），少了它
        # verilator_coverage 的 --annotate / --write-info 就找不到源文件行。
        payload = "".join(f"{FIELD_SEP}{k}{KV_SEP}{v}" for k, v in p.fields)
        lines.append(f"C '{payload}' {p.count}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    return path


def normalize_file(value: str, root: Path) -> str:
    """绝对路径转 repo 相对 POSIX 路径，跨机器/CI 合并才有意义。"""
    if not value:
        return value
    p = Path(value)
    if not p.is_absolute():
        return p.as_posix()
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def normalize(points: list[Point], root: Path) -> list[Point]:
    out = []
    for p in points:
        f = p.get("f")
        out.append(p.replace(f=normalize_file(f, root)) if f else p)
    return out


def merge(groups: list[list[Point]]) -> list[Point]:
    """同 key 计数求和（与 verilator_coverage --write 的语义一致），字段顺序取首次出现。"""
    acc: dict[tuple, list] = {}
    for pts in groups:
        for p in pts:
            cur = acc.get(p.key)
            if cur is None:
                acc[p.key] = [p.fields, p.count]
            else:
                cur[1] += p.count
    return [Point(fields, count) for _, (fields, count) in sorted(acc.items())]


def select(points: list[Point], keep) -> list[Point]:
    return [p for p in points if keep(p)]
