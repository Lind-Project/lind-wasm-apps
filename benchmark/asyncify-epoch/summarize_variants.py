#!/usr/bin/env python3
"""Summarize run_variants.sh logs into a markdown table.

Usage: ./summarize_variants.py [results_dir]
Default: benchmark/asyncify-epoch/output/thp-always (or VARIANT_RESULTS_DIR, or BENCHMARK_DIR).

Native and wasmtime times are taken from whichever variant's logs contain
them (the first variant of a BASELINE=1 run). Lind times come from each
variant's own logs.
"""
import math
import os
import re
import sys
from pathlib import Path

VARIANTS = ["both", "asyncify", "epoch", "none"]


def times(path):
    out, sec = {}, None
    for line in open(path, errors="replace"):
        m = re.match(r"^ (Native ELF|Wasmtime|Lind)\s*$", line)
        if m:
            sec = m.group(1)
        m = re.search(r"([\d.]+) (?:\+- [\d.]+ )?seconds time elapsed", line)
        if m and sec:
            out[sec] = float(m.group(1))
            sec = None
    return out


def geomean(v):
    return math.exp(sum(map(math.log, v)) / len(v)) if v else float("nan")


def main():
    base = Path(os.environ.get("BENCHMARK_DIR", Path(__file__).resolve().parents[1])).expanduser().resolve()
    results = Path(os.environ.get("VARIANT_RESULTS_DIR", base / "asyncify-epoch/output")).expanduser().resolve()
    root = sys.argv[1] if len(sys.argv) > 1 else results / "thp-always"
    variants = [v for v in VARIANTS if os.path.isdir(f"{root}/{v}")]
    benches = sorted({f[:-4] for v in variants for f in os.listdir(f"{root}/{v}") if f.endswith(".log")})

    print("| benchmark | native (s) | wasmtime (s) | "
          + " | ".join(f"lind {v} (s)" for v in variants) + " | "
          + " | ".join(f"{v}/native" for v in variants) + " |")
    print("|---|" + "---:|" * (2 + 2 * len(variants)))

    ratios = {v: [] for v in variants}
    for b in benches:
        t = {v: times(f"{root}/{v}/{b}.log") for v in variants if os.path.exists(f"{root}/{v}/{b}.log")}
        native = next((x["Native ELF"] for x in t.values() if "Native ELF" in x), None)
        wasm = next((x["Wasmtime"] for x in t.values() if "Wasmtime" in x), None)
        lind = {v: t.get(v, {}).get("Lind") for v in variants}

        cell = lambda x: f"{x:.4f}" if x is not None else "fail"
        rel = []
        for v in variants:
            if native and lind[v]:
                ratios[v].append(lind[v] / native)
                rel.append(f"{lind[v] / native:.2f}x")
            else:
                rel.append("-")
        print(f"| {b} | {cell(native)} | {cell(wasm)} | "
              + " | ".join(cell(lind[v]) for v in variants) + " | " + " | ".join(rel) + " |")

    print(f"| **geomean** | | | " + " | " * (len(variants) - 1) + " | "
          + " | ".join(f"**{geomean(ratios[v]):.2f}x**" for v in variants) + " |")


if __name__ == "__main__":
    main()
