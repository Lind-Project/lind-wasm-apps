#!/usr/bin/env bash
set -uo pipefail

# Run every PolyBench benchmark (native / wasmtime / lind) under each
# transparent-huge-page mode and record dTLB behaviour alongside time.
#
# Usage:
#   ./run_thp_sweep.sh                 # modes: always madvise
#   THP_MODES="always" ./run_thp_sweep.sh
#   BENCH_REPEATS=10 ./run_thp_sweep.sh 2mm gemm   # subset of benchmarks
#
# Output (override the root with THP_RESULTS_DIR):
#   benchmark/thp-tlb/output/thp-<mode>/<bench>.log
#   benchmark/thp-tlb/output/thp-summary.csv, benchmark/thp-tlb/output/thp-summary.md
#
# The host THP setting is restored on exit (including Ctrl-C).
# PolyBench sources and run_benchmark.sh are shared from ../polybench.

SUITE_DIR="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd -P)"
POLYBENCH_ROOT="$(cd -- "$SUITE_DIR/../polybench" && pwd -P)"
source "$SUITE_DIR/../scripts/benchmark_paths.sh"
export POLYBENCH_RESULTS_DIR="$(realpath -m -- "${THP_RESULTS_DIR:-$BENCHMARK_DIR/thp-tlb/output}")"
export BENCH_CAPTURE_LOG=0
cd "$POLYBENCH_ROOT"

THP_FILE=/sys/kernel/mm/transparent_hugepage/enabled
THP_MODES="${THP_MODES:-always madvise}"

export BENCH_REPEATS="${BENCH_REPEATS:-10}"
export BENCH_PROFILE=0
export PERF_EVENTS="${PERF_EVENTS:-task-clock,page-faults,cpu_core/cycles/,cpu_core/instructions/,cpu_core/cache-misses/,cpu_core/dTLB-loads/,cpu_core/dTLB-load-misses/,cpu_core/dtlb_load_misses.walk_active/,cpu_core/dtlb_load_misses.walk_completed_2m_4m/}"

if [[ $# -gt 0 ]]; then
    BENCHMARKS=("$@")
else
    BENCHMARKS=(
        2mm 3mm adi atax bicg cholesky correlation covariance deriche
        doitgen durbin fdtd-2d floyd-warshall gemm gemver gesummv
        gramschmidt heat-3d jacobi-1d jacobi-2d lu ludcmp mvt nussinov
        seidel-2d symm syr2k syrk trisolv trmm
    )
fi

ORIG_THP="$(grep -o '\[[a-z]*\]' "$THP_FILE" | tr -d '[]')"

restore_thp() {
    echo "$ORIG_THP" | sudo tee "$THP_FILE" >/dev/null
    echo "[thp] restored: $(cat "$THP_FILE")"
}
trap restore_thp EXIT
trap 'exit 130' INT TERM

for mode in $THP_MODES; do
    echo "$mode" | sudo tee "$THP_FILE" >/dev/null
    echo "[thp] set: $(cat "$THP_FILE")"

    out="$POLYBENCH_RESULTS_DIR/thp-$mode"
    mkdir -p "$out"
    : > "$out/failed.txt"

    for bench in "${BENCHMARKS[@]}"; do
        echo "========================================"
        echo " [$mode] $bench"
        echo "========================================"

        if POLYBENCH_RESULTS_DIR="$out" ./run_benchmark.sh "$bench" > "$out/$bench.log" 2>&1; then
            echo "[PASS] $bench"
        else
            echo "[FAIL] $bench (see $out/$bench.log)"
            echo "$bench" >> "$out/failed.txt"
        fi
    done
done

python3 "$SUITE_DIR/summarize_thp.py" "$POLYBENCH_RESULTS_DIR"
