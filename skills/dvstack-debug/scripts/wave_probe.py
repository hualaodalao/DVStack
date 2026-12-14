#!/usr/bin/env python3
"""Read-only waveform probe for DvStack debug.

VCD is parsed with the standard library. FSDB is converted on demand with Verdi's
fsdb2vcd (only the requested scope/signals/time window) and then parsed as VCD.
FST/GHW need pywellen, which is an optional dependency and not implemented here yet.

Nothing in the repo or in a run directory is modified. The only file ever written is
a converted intermediate VCD inside a temporary directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TS_RE = re.compile(r"^\s*(\d+)\s*(fs|ps|ns|us|ms|s)\s*$")
TO_NS = {"fs": 1e-6, "ps": 1e-3, "ns": 1.0, "us": 1e3, "ms": 1e6, "s": 1e9}


class ProbeError(Exception):
    pass


def norm_path(text: str) -> str:
    """FSDB hierarchy paths (/top/dut/sig) and VCD paths (top.dut.sig) name the same signal."""
    return text.strip().lstrip("/").replace("/", ".")


class Signal:
    __slots__ = ("id", "name", "width", "path", "kind", "base", "leaf")

    def __init__(self, sid, name, width, path, kind):
        self.id, self.name, self.width, self.path, self.kind = sid, name, width, path, kind
        # VCD 向量名带位宽后缀（addr[9:0]）；选择器按去掉后缀的形式也能匹配
        self.base = re.sub(r"\[[^\]]*\]", "", path)
        self.leaf = re.sub(r"\[[^\]]*\]", "", name)

    def as_dict(self):
        return {"id": self.id, "name": self.name, "width": self.width,
                "path": self.path, "type": self.kind}

    def matches(self, wanted: set[str]) -> bool:
        return bool(wanted & {self.path, self.base, self.name, self.leaf})


class Vcd:
    """Streaming VCD reader: header first, value changes on demand."""

    def __init__(self, path: Path):
        self.path = path
        self.timescale = ""
        self.ns_per_tick = 1.0
        self.signals: list[Signal] = []
        self.by_id: dict[str, Signal] = {}
        self.scopes: list[str] = []
        self._body_offset = 0
        self._read_header()

    def _read_header(self):
        stack: list[str] = []
        with self.path.open(errors="replace") as fh:
            while True:
                line = fh.readline()
                if not line:
                    raise ProbeError(f"{self.path}: no $enddefinitions; not a VCD file")
                tok = line.split()
                if not tok:
                    continue
                if tok[0] == "$enddefinitions":
                    self._body_offset = fh.tell()
                    return
                if tok[0] == "$scope":
                    stack.append(tok[2])
                    self.scopes.append(".".join(stack))
                elif tok[0] == "$upscope":
                    if stack:
                        stack.pop()
                elif tok[0] == "$timescale":
                    body = " ".join(tok[1:-1]) if tok[-1] == "$end" else " ".join(tok[1:])
                    self.timescale = body.strip()
                    m = TS_RE.match(self.timescale)
                    if m:
                        self.ns_per_tick = int(m.group(1)) * TO_NS[m.group(2)]
                elif tok[0] == "$var":
                    # $var <type> <width> <id> <name> [array range] $end
                    end = tok.index("$end") if "$end" in tok else len(tok)
                    if end < 5:
                        continue
                    kind, width, sid, name = tok[1], int(tok[2]), tok[3], tok[4]
                    if end > 5:
                        name += "".join(tok[5:end])
                    path = ".".join([*stack, name])
                    sig = Signal(sid, name, width, path, kind)
                    self.signals.append(sig)
                    self.by_id[sid] = sig

    def select(self, scope=None, signals=None, pattern=None) -> list[Signal]:
        wanted = None
        if signals:
            wanted = {norm_path(s.strip()) for s in signals.split(",") if s.strip()}
        scope = norm_path(scope) if scope else None
        out = []
        for sig in self.signals:
            if scope and not any(p == scope or p.startswith(scope + ".")
                                 for p in (sig.path, sig.base)):
                continue
            if wanted is not None and not sig.matches(wanted):
                continue
            if pattern and not re.search(pattern, sig.path):
                continue
            out.append(sig)
        if wanted is not None:
            seen = set()
            for s in out:
                seen |= {s.path, s.base, s.name, s.leaf}
            missing = wanted - seen
            if missing:
                raise ProbeError(f"signal not found: {', '.join(sorted(missing))}")
        return out

    def changes(self, ids: set[str], start: int, stop: int | None, max_events: int):
        """Yield (time, id, value) for ids in [start, stop]; carry state from time 0."""
        state: dict[str, str] = {}
        events = 0
        truncated = False
        now = 0
        with self.path.open(errors="replace") as fh:
            fh.seek(self._body_offset)
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                if line[0] == "#":
                    now = int(line[1:])
                    if stop is not None and now > stop:
                        break
                    continue
                if line[0] == "$":
                    continue
                if line[0] in "bBrR":
                    parts = line.split()
                    if len(parts) < 2:
                        continue
                    pairs = [(parts[1], parts[0][1:].lower())]
                else:
                    pairs = [(tok[1:], tok[0].lower()) for tok in line.split()
                             if tok and tok[0] in "01xzXZ" and len(tok) > 1]
                for sid, value in pairs:
                    events += 1
                    if events > max_events:
                        truncated = True
                        break
                    prev = state.get(sid)
                    state[sid] = value
                    if sid in ids and prev != value and now >= start:
                        yield now, sid, value
                if truncated:
                    break
        self.truncated = truncated
        self.events = events

    def value_at(self, ids: set[str], at: int, max_events: int):
        state: dict[str, tuple[int, str]] = {}
        for t, sid, value in self.changes(ids, 0, at, max_events):
            state[sid] = (t, value)
        return state


def find_converter(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise ProbeError(f"fsdb2vcd not found at {p}")
        return p
    found = shutil.which("fsdb2vcd")
    if found:
        return Path(found)
    for var in ("VERDI_HOME", "NOVAS_HOME"):
        root = os.environ.get(var)
        if root:
            p = Path(root) / "bin" / "fsdb2vcd"
            if p.is_file():
                return p
    raise ProbeError("fsdb2vcd not found; install Verdi and put it on PATH, "
                     "or set VERDI_HOME, or pass --fsdb2vcd <path>")


def convert_args(fsdb: Path, out: Path, scope, signals, level, window, time_unit) -> list[str]:
    cmd = ["fsdb2vcd", str(fsdb)]
    if signals:
        cmd += ["-s", *[s.strip() for s in signals.split(",") if s.strip()]]
    elif scope:
        cmd += ["-s", scope, "-level", str(0 if level is None else level)]
    if window:
        cmd += ["-bt", f"{window[0]}{time_unit}", "-et", f"{window[1]}{time_unit}"]
    cmd += ["-o", str(out)]
    return cmd


def fsdb_to_vcd(fsdb: Path, args, workdir: Path) -> Path:
    if not (args.scope or args.signals or args.window):
        raise ProbeError("FSDB needs a selector: pass --scope, --signals or --window "
                         "(converting a whole FSDB can be enormous)")
    conv = find_converter(args.fsdb2vcd)
    cmd = convert_args(fsdb, Path("out.vcd"), args.scope, args.signals, args.level,
                       args.window, args.time_unit)
    key = hashlib.sha256(f"{fsdb.resolve()}|{fsdb.stat().st_mtime_ns}|{fsdb.stat().st_size}"
                         f"|{' '.join(cmd[1:-2])}".encode()).hexdigest()[:16]
    out = workdir / f"{key}.vcd"
    if args.cache and out.is_file():
        return out
    real = [str(conv), *cmd[1:-2], "-o", str(out)]
    proc = subprocess.run(real, capture_output=True, text=True, timeout=args.timeout)
    if proc.returncode != 0 or not out.is_file():
        raise ProbeError(f"fsdb2vcd failed (rc={proc.returncode}): "
                         f"{(proc.stderr or proc.stdout).strip()[:800]}")
    return out


def parse_time(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise ProbeError(f"time must be an integer number of ticks: {text}")


def emit(payload: dict, as_json: bool, lines: list[str]):
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print("\n".join(lines))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read-only waveform probe (VCD / FSDB)")
    ap.add_argument("wave", help="waveform file: .vcd, .fsdb (FST/GHW need pywellen)")
    ap.add_argument("--list", action="store_true", help="list scopes and signals")
    ap.add_argument("--timescale", action="store_true", help="print the time unit")
    ap.add_argument("--at", help="value of the selected signals at this time (ticks)")
    ap.add_argument("--window", nargs=2, metavar=("T0", "T1"), help="transitions inside [T0, T1]")
    ap.add_argument("--edges", help="transition times of one signal")
    ap.add_argument("--scope", help="restrict to a scope (VCD path prefix, FSDB hierarchy path)")
    ap.add_argument("--signals", help="comma separated signal paths or names")
    ap.add_argument("--filter", help="regex on the full signal path")
    ap.add_argument("--level", type=int, help="FSDB -level: 0 includes submodules, 1 excludes them")
    ap.add_argument("--max-events", type=int, default=2_000_000)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fsdb2vcd", help="explicit path to the converter")
    ap.add_argument("--time-unit", default="ns", help="unit of --window for FSDB (default ns)")
    ap.add_argument("--cache", action="store_true", help="reuse a converted VCD across queries")
    ap.add_argument("--keep-converted", action="store_true", help="keep and print the intermediate VCD")
    ap.add_argument("--tmpdir", help="where to put the intermediate VCD (default: system temp)")
    ap.add_argument("--timeout", type=int, default=600, help="fsdb2vcd timeout in seconds")
    args = ap.parse_args(argv)

    primaries = [args.list, args.timescale, args.at is not None, args.edges is not None]
    n = sum(bool(p) for p in primaries)
    if args.window is not None:
        # --window is a query mode on its own, and a range modifier for list/timescale/edges
        if args.at is not None or n > 1:
            ap.error("--window combines only with --list, --timescale or --edges")
    elif n != 1:
        ap.error("pick exactly one of --list / --timescale / --at / --window / --edges")

    path = Path(args.wave)
    if not path.is_file():
        raise ProbeError(f"waveform not found: {path}")
    suffix = path.suffix.lower()
    if suffix in (".fst", ".ghw"):
        raise ProbeError(f"{suffix} needs pywellen (optional dependency, not installed); "
                         "convert to VCD, or use a backend that dumps VCD")
    if suffix not in (".vcd", ".fsdb"):
        raise ProbeError(f"unsupported waveform format: {suffix}")

    workdir = Path(args.tmpdir) if args.tmpdir else Path(tempfile.mkdtemp(prefix="dvstack-wave-"))
    workdir.mkdir(parents=True, exist_ok=True)
    converted = None
    try:
        if suffix == ".fsdb":
            converted = fsdb_to_vcd(path, args, workdir)
            vcd = Vcd(converted)
        else:
            vcd = Vcd(path)

        window = None
        if args.window:
            t0, t1 = parse_time(args.window[0]), parse_time(args.window[1])
            if suffix == ".fsdb":
                # --window is in --time-unit for FSDB; normalize to VCD ticks after conversion
                f = TO_NS.get(args.time_unit)
                if f is None:
                    raise ProbeError(f"unknown time unit: {args.time_unit}")
                t0 = int(t0 * f / vcd.ns_per_tick)
                t1 = int(t1 * f / vcd.ns_per_tick)
            window = (t0, t1)

        if args.timescale:
            emit({"timescale": vcd.timescale, "ns_per_tick": vcd.ns_per_tick}, args.json,
                 [f"timescale: {vcd.timescale}  (1 tick = {vcd.ns_per_tick} ns)"])
            return 0

        if args.list:
            sel = vcd.select(args.scope, args.signals, args.filter)
            lines = [f"timescale: {vcd.timescale}", f"scopes: {len(vcd.scopes)}",
                     f"signals: {len(vcd.signals)} (selected {len(sel)})"]
            lines += [f"  {s.path}  [{s.width}] {s.kind} id={s.id}" for s in sel]
            emit({"timescale": vcd.timescale, "scope_count": len(vcd.scopes),
                  "signal_count": len(vcd.signals),
                  "signals": [s.as_dict() for s in sel]}, args.json, lines)
            return 0

        if not (args.scope or args.signals or args.filter or args.edges):
            raise ProbeError("select signals with --scope, --signals or --filter "
                             "(a value query over the whole dump is not useful)")
        sel = vcd.select(args.scope, args.signals, args.filter)
        if not sel:
            raise ProbeError("no signal selected; pass --scope, --signals or --filter")
        ids = {s.id for s in sel}
        name_of = {s.id: s.path for s in sel}

        if args.at is not None:
            at = parse_time(args.at)
            state = vcd.value_at(ids, at, args.max_events)
            rows = [{"signal": name_of[i], "value": state.get(i, (None, "x"))[1],
                     "last_change": state.get(i, (None, None))[0]} for i in sorted(ids, key=lambda x: name_of[x])]
            lines = [f"time: {at}  timescale: {vcd.timescale}"]
            lines += [f"  {r['signal']} = {r['value']}  (last change {r['last_change']})" for r in rows]
            emit({"time": at, "timescale": vcd.timescale, "values": rows}, args.json, lines)
            return 0

        if args.edges is not None:
            one = vcd.select(args.scope, args.edges, args.filter)
            if len(one) != 1:
                raise ProbeError(f"--edges needs exactly one signal, matched {len(one)}")
            sid = one[0].id
            start, stop = window if window else (0, None)
            times = [t for t, i, _ in vcd.changes({sid}, start, stop, args.max_events)]
            emit({"signal": one[0].path, "edges": times,
                  "truncated": getattr(vcd, "truncated", False)}, args.json,
                 [f"{one[0].path}: {len(times)} edges"] + [f"  {t}" for t in times])
            return 0

        start, stop = window
        rows = [{"time": t, "signal": name_of[i], "value": v}
                for t, i, v in vcd.changes(ids, start, stop, args.max_events)]
        lines = [f"window: [{start}, {stop}]  timescale: {vcd.timescale}",
                 f"transitions: {len(rows)}"]
        lines += [f"  {r['time']}  {r['signal']} = {r['value']}" for r in rows]
        if getattr(vcd, "truncated", False):
            lines.append(f"TRUNCATED at --max-events {args.max_events}")
        emit({"window": [start, stop], "timescale": vcd.timescale, "transitions": rows,
              "truncated": getattr(vcd, "truncated", False)}, args.json, lines)
        return 0
    finally:
        if converted is not None:
            if args.keep_converted:
                print(f"converted: {converted}", file=sys.stderr)
            elif not args.cache:
                converted.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ProbeError as exc:
        print(f"wave_probe: {exc}", file=sys.stderr)
        sys.exit(2)
