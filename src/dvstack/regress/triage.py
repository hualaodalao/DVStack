import re

UVM_RE = re.compile(
    r"UVM_(?:ERROR|FATAL)\s+\S+?\(\d+\)\s+@\s+\S+:\s+\S+\s+\[(?P<id>[^\]]*)\]\s*(?P<msg>.*)")
CRASH_RE = re.compile(
    r"^\s*(?P<msg>%Error\b.*|%Fatal\b.*|Fatal\b.*|Segmentation fault.*|Aborted.*|"
    r".*\bAssertion\b.*failed.*|.*:\s*command not found.*)$", re.M)
PATH_RE = re.compile(r"(?:/[\w.\-]+){2,}")
HEX_RE = re.compile(r"\b0x[0-9a-fA-F]+\b")
NUM_RE = re.compile(r"(?<![\w.])\d+(?![\w.])")
MSG_LIMIT = 120


def first_error(text: str) -> dict | None:
    """日志里第一条 UVM_ERROR/UVM_FATAL（取 [id] 与消息）；没有则退而取崩溃行。"""
    m = UVM_RE.search(text)
    if m:
        line = m.group(0).strip()
        return {"id": m.group("id"), "msg": m.group("msg").strip()[:MSG_LIMIT], "line": line}
    m = CRASH_RE.search(text)
    if m:
        line = m.group("msg").strip()
        return {"id": "CRASH", "msg": line[:MSG_LIMIT], "line": line}
    return None


def normalize(msg: str) -> str:
    """把地址、路径、裸数字换成占位符，让同一条报错的多个实例聚成一簇。"""
    s = PATH_RE.sub("PATH", msg)
    s = HEX_RE.sub("0xX", s)
    s = NUM_RE.sub("N", s)
    return re.sub(r"\s+", " ", s).strip()


def signature(kind: str, err: dict | None, reason: str) -> str:
    if err is None:
        return f"{kind}|{reason or 'unknown'}"
    return f"{kind}|{err['id']}|{normalize(err['msg'])}"


def cluster(results: list[dict]) -> list[dict]:
    """按签名聚类 bad job；次数多的在前，同次数按签名排序。"""
    groups: dict[str, dict] = {}
    for r in results:
        if r.get("verdict") != "bad":
            continue
        sig = r.get("cluster") or signature(r["kind"], None, r.get("reason", ""))
        g = groups.setdefault(sig, {
            "sig": sig, "kind": r["kind"], "error_id": r.get("error_id", ""),
            "error_msg": r.get("error_msg", ""), "count": 0,
            "tests": set(), "configs": set(), "seeds": set(), "tps": set(), "example": None,
        })
        g["count"] += 1
        g["tests"].add(r["test"])
        g["configs"].add(r["config"])
        g["seeds"].add(r["seed"])
        if r.get("tp"):
            g["tps"].add(r["tp"])
        if g["example"] is None:
            g["example"] = {"test": r["test"], "config": r["config"], "seed": r["seed"],
                            "log": r.get("log", ""), "error_line": r.get("error_line", "")}
    out = []
    for g in groups.values():
        g["tests"], g["configs"] = sorted(g["tests"]), sorted(g["configs"])
        g["seeds"], g["tps"] = sorted(g["seeds"]), sorted(g["tps"])
        out.append(g)
    return sorted(out, key=lambda g: (-g["count"], g["sig"]))
