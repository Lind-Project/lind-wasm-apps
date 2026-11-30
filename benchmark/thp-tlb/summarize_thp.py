#!/usr/bin/env python3
"""Summarize run_thp_sweep.sh logs into CSV and Markdown tables.

Usage: summarize_thp.py [results_dir]
Default: benchmark/thp-tlb/output (or THP_RESULTS_DIR, or BENCHMARK_DIR/thp-tlb/output).
"""

import csv
import os
import re
import sys
from pathlib import Path

RUNTIMES = {"Native ELF": "native", "Wasmtime": "wasmtime", "Lind": "lind"}

EVENT_RE = re.compile(r"^\s*([\d.,]+)\s+(?:msec\s+)?(\S+)")
TIME_RE = re.compile(r"^\s*([\d.]+)\s+(?:\+-\s+([\d.]+)\s+)?seconds time elapsed")


def parse_log(path):
    """Return {runtime: {event: value, 'time': s, 'time_err': s}}."""
    out = {}
    current = None
    in_stats = False
    for line in path.read_text(errors="replace").splitlines():
        stripped = line.strip()
        if stripped in RUNTIMES:
            current = RUNTIMES[stripped]
            in_stats = False
            continue
        if current is None:
            continue
        if stripped.startswith("Performance counter stats"):
            in_stats = True
            out[current] = {}
            continue
        if not in_stats:
            continue
        m = TIME_RE.match(line)
        if m:
            out[current]["time"] = float(m.group(1))
            out[current]["time_err"] = float(m.group(2) or 0)  # no +- with a single repeat
            in_stats = False
            continue
        m = EVENT_RE.match(line)
        if m:
            try:
                out[current][m.group(2)] = float(m.group(1).replace(",", ""))
            except ValueError:
                pass
    return out


def ev(d, name):
    return d.get(f"cpu_core/{name}/", d.get(name))


def main():
    base = Path(os.environ.get("BENCHMARK_DIR", Path(__file__).resolve().parents[1])).expanduser().resolve()
    root = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("THP_RESULTS_DIR", base / "thp-tlb/output")).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    rows = []
    for mode_dir in sorted(root.glob("thp-*")):
        if not mode_dir.is_dir():
            continue
        mode = mode_dir.name[len("thp-"):]
        for log in sorted(mode_dir.glob("*.log")):
            stats = parse_log(log)
            native_t = stats.get("native", {}).get("time")
            for rt in ("native", "wasmtime", "lind"):
                d = stats.get(rt)
                if not d or "time" not in d:
                    continue
                cycles = ev(d, "cycles")
                walk = ev(d, "dtlb_load_misses.walk_active")
                rows.append({
                    "thp": mode,
                    "benchmark": log.stem,
                    "runtime": rt,
                    "time_s": d["time"],
                    "time_err_s": d["time_err"],
                    "slowdown_vs_native": (d["time"] / native_t) if native_t else None,
                    "dTLB_load_misses": ev(d, "dTLB-load-misses"),
                    "dTLB_loads": ev(d, "dTLB-loads"),
                    "walks_2m": ev(d, "dtlb_load_misses.walk_completed_2m_4m"),
                    "walk_active_pct": (100 * walk / cycles) if walk and cycles else None,
                    "cycles": cycles,
                    "instructions": ev(d, "instructions"),
                    "cache_misses": ev(d, "cache-misses"),
                    "page_faults": ev(d, "page-faults"),
                })

    if not rows:
        print(f"no thp-* logs found under {root}")
        return

    fields = list(rows[0].keys())
    with open(root / "thp-summary.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    def fmt(v, spec):
        return "-" if v is None else format(v, spec)

    lines = []
    for mode in sorted({r["thp"] for r in rows}):
        lines += [f"## THP = {mode}", "",
                  "| benchmark | runtime | time (s) | vs native | dTLB-load-misses | walk active % |",
                  "|---|---|---:|---:|---:|---:|"]
        for r in (r for r in rows if r["thp"] == mode):
            lines.append(
                f"| {r['benchmark']} | {r['runtime']} | {fmt(r['time_s'], '.4f')} "
                f"| {fmt(r['slowdown_vs_native'], '.2f')}x "
                f"| {fmt(r['dTLB_load_misses'], ',.0f')} "
                f"| {fmt(r['walk_active_pct'], '.1f')} |")
        lines.append("")
    (root / "thp-summary.md").write_text("\n".join(lines))
    print("\n".join(lines))
    print(f"wrote {root / 'thp-summary.csv'} and {root / 'thp-summary.md'}")


if __name__ == "__main__":
    main()
