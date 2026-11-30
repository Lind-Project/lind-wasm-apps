#!/usr/bin/env python3
"""Plot native / wasmtime / lind slowdown per benchmark from thp-summary.csv.

Writes one SVG per THP mode (alongside the input CSV). Stdlib only, so it runs
on machines without matplotlib. Both charts share benchmark order and y-scale
so they can be compared side by side.

Usage: python3 plot_thp.py [summary.csv]
Default: benchmark/thp-tlb/output/thp-summary.csv (or THP_RESULTS_DIR, or BENCHMARK_DIR).
"""
import csv
import math
import os
import sys
from collections import defaultdict
from html import escape

HERE = os.path.dirname(os.path.realpath(__file__))
BENCHMARK_DIR = os.path.abspath(os.path.expanduser(os.environ.get("BENCHMARK_DIR", os.path.join(HERE, ".."))))
RESULT_DIR = os.path.abspath(os.path.expanduser(os.environ.get("THP_RESULTS_DIR", os.path.join(BENCHMARK_DIR, "thp-tlb", "output"))))
CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(RESULT_DIR, "thp-summary.csv")
OUT_DIR = os.path.dirname(os.path.abspath(CSV_PATH))

MODES = ["madvise", "always"]
SERIES = [("wasmtime", "#2a78d6"), ("lind", "#eb6834")]  # native is the 1x line
SURFACE = "#ffffff"
INK = "#1f1f1e"
INK_2 = "#5f5e5a"
GRID = "#e6e5e0"
FONT = "system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"

W, H = 1600, 900
ML, MR, MT, MB = 80, 30, 150, 150


def load(path):
    data = defaultdict(dict)  # (mode, bench) -> runtime -> row
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            data[(r["thp"], r["benchmark"])][r["runtime"]] = r
    return data


def geomean(xs):
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def render(mode, benches, data, ymax):
    pw, ph = W - ML - MR, H - MT - MB
    group = pw / len(benches)
    bar = min(22, (group - 10) / 2)
    y = lambda v: MT + ph - v / ymax * ph

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        f'font-family="{FONT}">',
        f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>',
        f'<text x="{ML}" y="52" font-size="30" font-weight="600" fill="{INK}">'
        f'PolyBench slowdown vs native — THP = {mode}</text>',
    ]

    gm = {rt: geomean([float(data[(mode, b)][rt]["slowdown_vs_native"]) for b in benches])
          for rt, _ in SERIES}
    out.append(f'<text x="{ML}" y="86" font-size="18" fill="{INK_2}">'
               f'Wall time ÷ native wall time (lower is better). Geomean: '
               f'wasmtime {gm["wasmtime"]:.2f}×, lind {gm["lind"]:.2f}×</text>')

    # Legend
    lx = ML
    for name, color in SERIES:
        out.append(f'<rect x="{lx}" y="108" width="16" height="16" rx="3" fill="{color}"/>')
        out.append(f'<text x="{lx + 24}" y="122" font-size="18" fill="{INK}">{name}</text>')
        lx += 24 + len(name) * 10 + 28
    out.append(f'<line x1="{lx}" y1="116" x2="{lx + 28}" y2="116" stroke="{INK}" '
               f'stroke-width="2" stroke-dasharray="6 4"/>')
    out.append(f'<text x="{lx + 36}" y="122" font-size="18" fill="{INK}">native (1×)</text>')

    # Grid + y axis
    for t in range(0, int(ymax) + 1):
        out.append(f'<line x1="{ML}" y1="{y(t):.1f}" x2="{W - MR}" y2="{y(t):.1f}" '
                   f'stroke="{GRID}" stroke-width="1"/>')
        out.append(f'<text x="{ML - 12}" y="{y(t) + 6:.1f}" font-size="16" fill="{INK_2}" '
                   f'text-anchor="end">{t}×</text>')

    # Bars
    for i, b in enumerate(benches):
        gx = ML + i * group + (group - 2 * bar - 2) / 2
        native = data[(mode, b)]["native"]
        for j, (rt, color) in enumerate(SERIES):
            r = data[(mode, b)][rt]
            v = float(r["slowdown_vs_native"])
            x, top, base = gx + j * (bar + 2), y(v), y(0)
            tip = (f'{b} · {rt}: {v:.2f}× native\n'
                   f'{float(r["time_s"]):.4g} s ± {float(r["time_err_s"]):.2g} '
                   f'(native {float(native["time_s"]):.4g} s)')
            # Bar with 4px rounded top, square base
            rad = min(4, bar / 2, base - top)
            out.append(
                f'<path d="M{x:.1f},{base:.1f} V{top + rad:.1f} Q{x:.1f},{top:.1f} {x + rad:.1f},{top:.1f} '
                f'H{x + bar - rad:.1f} Q{x + bar:.1f},{top:.1f} {x + bar:.1f},{top + rad:.1f} V{base:.1f} Z" '
                f'fill="{color}"><title>{escape(tip)}</title></path>')
        cx = ML + i * group + group / 2
        out.append(f'<text transform="translate({cx:.1f},{MT + ph + 16}) rotate(-45)" font-size="16" '
                   f'fill="{INK}" text-anchor="end">{escape(b)}</text>')

    # Baseline and native reference line (drawn over bars)
    out.append(f'<line x1="{ML}" y1="{y(0):.1f}" x2="{W - MR}" y2="{y(0):.1f}" stroke="{INK_2}" stroke-width="1"/>')
    out.append(f'<line x1="{ML}" y1="{y(1):.1f}" x2="{W - MR}" y2="{y(1):.1f}" stroke="{INK}" '
               f'stroke-width="2" stroke-dasharray="6 4"/>')
    out.append('</svg>')
    return "\n".join(out)


def main():
    data = load(CSV_PATH)
    benches = sorted({b for (_, b) in data})
    # Shared order: worst lind slowdown under madvise first.
    benches.sort(key=lambda b: -float(data[("madvise", b)]["lind"]["slowdown_vs_native"]))
    peak = max(float(r["slowdown_vs_native"]) for rts in data.values() for r in rts.values())
    ymax = math.ceil(peak)
    for mode in MODES:
        path = os.path.join(OUT_DIR, f"thp-{mode}.svg")
        with open(path, "w") as f:
            f.write(render(mode, benches, data, ymax))
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
