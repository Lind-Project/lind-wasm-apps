#!/usr/bin/env bash
set -uo pipefail
POLYBENCH_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
source "$POLYBENCH_ROOT/../scripts/benchmark_paths.sh"
export POLYBENCH_RESULTS_DIR="$(realpath -m -- "${POLYBENCH_RESULTS_DIR:-$BENCHMARK_DIR/polybench/output}")"
export BENCH_CAPTURE_LOG=0
export BENCH_REPEATS="${BENCH_REPEATS:-${REPEATS:-10}}"

BENCHMARKS=(
    2mm
    3mm
    adi
    atax
    bicg
    cholesky
    correlation
    covariance
    deriche
    doitgen
    durbin
    fdtd-2d
    floyd-warshall
    gemm
    gemver
    gesummv
    gramschmidt
    heat-3d
    jacobi-1d
    jacobi-2d
    lu
    ludcmp
    mvt
    nussinov
    seidel-2d
    symm
    syr2k
    syrk
    trisolv
    trmm
)

[[ $# -eq 0 ]] || BENCHMARKS=("$@")
mkdir -p "$POLYBENCH_RESULTS_DIR"
: > "$POLYBENCH_RESULTS_DIR/failed.txt"
failed=0

for bench in "${BENCHMARKS[@]}"; do
    echo "========================================"
    echo "Running $bench"
    echo "========================================"

    if bash "$POLYBENCH_ROOT/run_benchmark.sh" "$bench" 2>&1 | tee "$POLYBENCH_RESULTS_DIR/${bench}.log"
    then
        echo "[PASS] $bench"
    else
        echo "[FAIL] $bench"
        echo "$bench" >> "$POLYBENCH_RESULTS_DIR/failed.txt"
        failed=1
    fi
done
exit "$failed"
