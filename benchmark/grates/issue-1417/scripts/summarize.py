#!/usr/bin/env python3
"""Turn run_eval.sh raw outputs into CSVs and markdown tables.

Usage: summarize.py <out_dir>   (reads <out_dir>/raw, writes <out_dir>/results)
Every number is the median over repeats.
"""
import csv
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

OUT = Path(sys.argv[1])
RAW = OUT / "raw"
RES = OUT / "results"
RES.mkdir(parents=True, exist_ok=True)

LABELS = {
    "native": "Native Linux",
    "lind": "Lind (no grate)",
    "geteuid": "geteuid grate",
    "strace": "strace",
    "witness": "witness",
    "netclamp": "net-routing-clamp (no-op inner)",
    "fsclamp": "fs-routing-clamp (no-op inner)",
    "clamp_imfs": "fs-routing-clamp + imfs",
    "tee_imfs": "fs-tee + imfs",
}


def med(xs):
    return statistics.median(xs) if xs else None


def fmt(v, digits=1):
    if v is None:
        return "—"
    if abs(v) >= 100:
        return f"{v:,.0f}"
    return f"{v:.{digits}f}"


def ratio(v, base):
    return f"{v / base:.2f}×" if v is not None and base else "—"


def write_csv(name, header, rows):
    with open(RES / name, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


md = []

# ------------------------------------------------------------------ hop
hop = defaultdict(list)  # (config, loops) -> [ns]
for p in sorted((RAW / "hop").glob("*.txt")):
    cfg, loops, _rep = p.stem.split(".")
    for line in p.read_text(errors="replace").splitlines():
        f = line.split("\t")
        if len(f) == 4 and f[0] == "geteuid":
            hop[(cfg, int(loops))].append(int(f[3]))
if hop:
    loops_list = sorted({k[1] for k in hop})
    rows = []
    md.append("## Grate hop: `sys_geteuid` (ns per call)\n")
    md.append("| loops | Native | Lind (no grate) | Lind + geteuid grate | hop cost (grate − Lind) | grate / native |")
    md.append("|---|---|---|---|---|---|")
    for n in loops_list:
        nat, lnd, grt = (med(hop.get((c, n), [])) for c in ("native", "lind", "geteuid"))
        hopc = grt - lnd if grt is not None and lnd is not None else None
        rows.append([n, nat, lnd, grt, hopc])
        md.append(f"| {n:,} | {fmt(nat)} | {fmt(lnd)} | {fmt(grt)} | {fmt(hopc)} | {ratio(grt, nat)} |")
    write_csv("hop_geteuid_ns.csv", ["loops", "native_ns", "lind_ns", "geteuid_grate_ns", "hop_cost_ns"], rows)
    md.append("")

# ------------------------------------------------------------------ fs
fs = defaultdict(list)  # (config, bench, size) -> [ns]
for p in sorted((RAW / "fs").glob("*.txt")):
    cfg, bench, _rep = p.stem.split(".")
    for line in p.read_text(errors="replace").splitlines():
        f = line.split("\t")
        if len(f) == 4 and f[0] in ("Read", "Write"):
            fs[(cfg, bench, int(f[1]))].append(int(f[3]))
if fs:
    cfgs = ["native", "lind", "strace", "witness", "fsclamp", "clamp_imfs", "tee_imfs"]
    rows = []
    for bench, title in (("fs_read", "pread"), ("fs_write", "pwrite")):
        sizes = sorted({k[2] for k in fs if k[1] == bench})
        md.append(f"## File system microbenchmark: `{bench}` ({title} on /tmp, ns per call)\n")
        md.append("| Config | " + " | ".join(f"{s} B" for s in sizes) + " | vs native (4 KiB) | vs Lind (4 KiB) |")
        md.append("|---|" + "---|" * (len(sizes) + 2))
        for c in cfgs:
            vals = [med(fs.get((c, bench, s), [])) for s in sizes]
            if all(v is None for v in vals):
                continue
            n4 = med(fs.get(("native", bench, 4096), []))
            l4 = med(fs.get(("lind", bench, 4096), []))
            v4 = med(fs.get((c, bench, 4096), []))
            md.append(f"| {LABELS[c]} | " + " | ".join(fmt(v) for v in vals) + f" | {ratio(v4, n4)} | {ratio(v4, l4)} |")
            rows += [[bench, c, s, v] for s, v in zip(sizes, vals)]
        md.append("")
    write_csv("fs_micro_ns.csv", ["bench", "config", "size_bytes", "median_ns"], rows)

# ------------------------------------------------------------------ lmbench
LMB = [  # name, label, unit, higher_is_better
    ("null", "syscall (getppid)", "µs", False),
    ("read", "read /dev/zero", "µs", False),
    ("write", "write /dev/null", "µs", False),
    ("stat", "stat", "µs", False),
    ("fstat", "fstat", "µs", False),
    ("open", "open+close", "µs", False),
    ("pipe", "pipe latency", "µs", False),
    ("unix", "AF_UNIX latency", "µs", False),
    ("fork", "fork+exit", "µs", False),
    ("bw_pipe", "pipe bandwidth", "MB/s", True),
    ("bw_file_rd", "file read bandwidth (16 MB)", "MB/s", True),
    ("fs_create", "file create (0 KB)", "files/s", True),
    ("fs_delete", "file delete (0 KB)", "files/s", True),
]


def lmb_value(path, name):
    if not path.exists():
        return None
    lines = [l for l in path.read_text(errors="replace").splitlines() if l.strip()]
    if not lines:
        return None
    if name in ("fs_create", "fs_delete"):
        for l in lines:
            f = l.split()
            if len(f) == 4 and f[0] == "0k":
                return float(f[2] if name == "fs_create" else f[3])
        return None
    if name == "bw_file_rd":
        f = lines[-1].split()
        return float(f[1]) if len(f) == 2 else None
    m = re.search(r":\s*([0-9.]+)\s*(microseconds|MB/sec)", lines[-1])
    return float(m.group(1)) if m else None


lmb_dir = RAW / "lmbench"
if lmb_dir.exists():
    cfgs = ["native", "lind", "strace", "witness", "fsclamp", "clamp_imfs"]
    vals = {}
    for name, *_ in LMB:
        fname = "fs" if name.startswith("fs_") else name
        for c in cfgs:
            vals[(c, name)] = lmb_value(lmb_dir / f"{c}.{fname}.txt", name)
    md.append("## lmbench\n")
    md.append("Each cell: value (ratio vs native). Latency: lower is better. Bandwidth and files/s: higher is better.\n")
    md.append("| Test | unit | " + " | ".join(LABELS[c] for c in cfgs) + " |")
    md.append("|---|---|" + "---|" * len(cfgs))
    rows = []
    for name, label, unit, hib in LMB:
        nat = vals[("native", name)]
        cells = []
        for c in cfgs:
            v = vals[(c, name)]
            if v is None:
                cells.append("failed")
            elif c == "native" or not nat:
                cells.append(fmt(v, 2))
            else:
                r = (nat / v) if hib else (v / nat)  # ratio expressed as slowdown
                cells.append(f"{fmt(v, 2)} ({r:.1f}×)")
            rows.append([name, unit, c, v])
        md.append(f"| {label} | {unit} | " + " | ".join(cells) + " |")
    md.append("\nRatios are slowdown vs native (for bandwidth/files/s: native ÷ value).\n")
    write_csv("lmbench.csv", ["test", "unit", "config", "value"], rows)

# ------------------------------------------------------------------ nginx
def wrk_parse(text):
    if "Requests/sec" not in text:
        return None
    rps = float(re.search(r"Requests/sec:\s*([0-9.]+)", text).group(1))

    def to_us(v, u):
        return float(v) * {"us": 1, "ms": 1000, "s": 1e6}[u]

    m = re.search(r"Latency\s+([0-9.]+)(us|ms|s)\s", text)
    avg = to_us(*m.groups()) if m else None
    m = re.search(r"\s99%\s+([0-9.]+)(us|ms|s)", text)
    p99 = to_us(*m.groups()) if m else None
    return rps, avg, p99


ng_dir = RAW / "nginx"
if ng_dir.exists():
    cfgs = ["native", "lind", "strace", "witness", "netclamp", "fsclamp", "clamp_imfs"]
    res = defaultdict(list)
    for p in sorted(ng_dir.glob("*.txt")):
        cfg, _rep = p.stem.split(".")
        r = wrk_parse(p.read_text(errors="replace"))
        if r:
            res[cfg].append(r)
    nat = med([r[0] for r in res["native"]]) if res["native"] else None
    lnd = med([r[0] for r in res["lind"]]) if res["lind"] else None
    md.append("## nginx (static 612 B page, wrk -t2 -c32)\n")
    md.append("| Config | requests/s | vs native | vs Lind | avg latency (µs) | p99 latency (µs) | runs |")
    md.append("|---|---|---|---|---|---|---|")
    rows = []
    for c in cfgs:
        rs = res.get(c, [])
        if not rs:
            md.append(f"| {LABELS[c]} | failed | | | | | 0 |")
            continue
        rps, avg, p99 = (med([r[i] for r in rs if r[i] is not None]) for i in range(3))
        md.append(f"| {LABELS[c]} | {fmt(rps)} | {rps / nat:.2f} | {rps / lnd:.2f} | {fmt(avg)} | {fmt(p99)} | {len(rs)} |")
        rows.append([c, rps, avg, p99, len(rs)])
    write_csv("nginx.csv", ["config", "requests_per_sec", "avg_latency_us", "p99_latency_us", "runs"], rows)
    md.append("")

(RES / "tables.md").write_text("\n".join(md) + "\n")
print("\n".join(md))
