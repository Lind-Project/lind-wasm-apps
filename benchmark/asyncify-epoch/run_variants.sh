#!/usr/bin/env bash
set -uo pipefail

# Run PolyBench under each Lind instrumentation variant with 2MB huge pages
# enabled, so results reflect compute speed rather than 4KB page-walk cost.
#
# Variants (what wasm-opt injects into the Lind guest):
#   none      no epoch, no asyncify
#   asyncify  --asyncify only
#   epoch     --epoch-injection only
#   both      --epoch-injection --asyncify (previous default)
#
# Usage:
#   ./run_variants.sh epoch                  # one variant, all benchmarks
#   ./run_variants.sh none epoch 2mm gemm    # several variants, subset
#   ./run_variants.sh all                    # all four variants
#
# Env:
#   THP_MODE=always|madvise   host THP setting during the run (default always)
#   BENCH_REPEATS=10          perf stat repeats
#   BASELINE=1                also measure native + wasmtime (once, with the
#                             first variant); 0 = Lind only (default 1)
#   BENCH_VERIFY_TIMEOUT=60   seconds before a hung Lind verify run is killed
#                             (asyncify-only builds may hang; they are logged
#                             as failed and the sweep continues)
#
#   LIND_WASM_ROOT=~/lind-wasm   where the variant lind-boot builds live
#   VARIANT_RESULTS_DIR=...      output root (default benchmark/asyncify-epoch/output)
#
# Runtime per variant (override any with LIND_BOOT_<VARIANT>=/path):
#   both      ../polybench/lind-build-saved/lind-boot.stock   (saved copy of stock build)
#   asyncify  $LIND_WASM_ROOT/build/lind-boot-no-epoch   (make lind-boot-no-epoch)
#   epoch     $LIND_WASM_ROOT/build/lind-boot-no-asyncify            (make lind-boot-no-asyncify)
#   none      $LIND_WASM_ROOT/build/lind-boot-no-epoch-no-asyncify   (make lind-boot-no-epoch-no-asyncify)
#
# Output: benchmark/asyncify-epoch/output/thp-<mode>/<variant>/<bench>.log
#         benchmark/asyncify-epoch/output/thp-<mode>/<variant>/failed.txt
#         benchmark/asyncify-epoch/output/thp-<mode>/summary.md
#
# Build the variant runtimes first with ./build_variants.sh.
# PolyBench sources and run_benchmark.sh are shared from ../polybench.
#
# The host THP setting is restored on exit (including Ctrl-C).
# For mmap-heavy guests, `madvise` only helps if the allocation is madvised;
# `always` is the safe choice for measuring the 2MB case.

SUITE_DIR="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd -P)"
POLYBENCH_ROOT="$(cd -- "$SUITE_DIR/../polybench" && pwd -P)"
source "$SUITE_DIR/../scripts/benchmark_paths.sh"
RESULTS_ROOT="$(realpath -m -- "${VARIANT_RESULTS_DIR:-$BENCHMARK_DIR/asyncify-epoch/output}")"
export BENCH_CAPTURE_LOG=0
cd "$POLYBENCH_ROOT"

ALL_VARIANTS=(none asyncify epoch both)
ALL_BENCHES=(
    2mm 3mm adi atax bicg cholesky correlation covariance deriche
    doitgen durbin fdtd-2d floyd-warshall gemm gemver gesummv
    gramschmidt heat-3d jacobi-1d jacobi-2d lu ludcmp mvt nussinov
    seidel-2d symm syr2k syrk trisolv trmm
)

THP_FILE=/sys/kernel/mm/transparent_hugepage/enabled
THP_MODE="${THP_MODE:-always}"
BASELINE="${BASELINE:-1}"

export BENCH_REPEATS="${BENCH_REPEATS:-10}"
export BENCH_PROFILE="${BENCH_PROFILE:-0}"
export BENCH_VERIFY_TIMEOUT="${BENCH_VERIFY_TIMEOUT:-60}"
export PERF_EVENTS="${PERF_EVENTS:-task-clock,page-faults,cpu_core/cycles/,cpu_core/instructions/,cpu_core/cache-misses/,cpu_core/dTLB-loads/,cpu_core/dTLB-load-misses/,cpu_core/dtlb_load_misses.walk_active/,cpu_core/dtlb_load_misses.walk_completed_2m_4m/}"

LIND_WASM_ROOT="${LIND_WASM_ROOT:-$HOME/lind-wasm}"
STOCK_BOOT="$POLYBENCH_ROOT/lind-build-saved/lind-boot.stock"
NO_EPOCH_BOOT="$LIND_WASM_ROOT/build/lind-boot-no-epoch"
NO_ASYNCIFY_BOOT="$LIND_WASM_ROOT/build/lind-boot-no-asyncify"
NO_EPOCH_NO_ASYNCIFY_BOOT="$LIND_WASM_ROOT/build/lind-boot-no-epoch-no-asyncify"

lind_boot_for() {
    case "$1" in
        both)     echo "${LIND_BOOT_BOTH:-$STOCK_BOOT}" ;;
        epoch)    echo "${LIND_BOOT_EPOCH:-$NO_ASYNCIFY_BOOT}" ;;
        asyncify) echo "${LIND_BOOT_ASYNCIFY:-$NO_EPOCH_BOOT}" ;;
        none)     echo "${LIND_BOOT_NONE:-$NO_EPOCH_NO_ASYNCIFY_BOOT}" ;;
    esac
}

# ---- argument parsing: leading variant names, remainder are benchmarks ----
VARIANTS=()
while [[ $# -gt 0 ]]; do
    case "$1" in
        all)                         VARIANTS=("${ALL_VARIANTS[@]}"); shift ;;
        none|asyncify|epoch|both)    VARIANTS+=("$1"); shift ;;
        *) break ;;
    esac
done
[[ ${#VARIANTS[@]} -gt 0 ]] || { sed -n '3,40p' "$SUITE_DIR/run_variants.sh"; exit 2; }

if [[ $# -gt 0 ]]; then BENCHMARKS=("$@"); else BENCHMARKS=("${ALL_BENCHES[@]}"); fi

case "$THP_MODE" in
    always|madvise) ;;
    *) echo "THP_MODE must be always or madvise" >&2; exit 2 ;;
esac

# ---- THP control ----
ORIG_THP="$(grep -o '\[[a-z]*\]' "$THP_FILE" | tr -d '[]')"
restore_thp() {
    echo "$ORIG_THP" | sudo tee "$THP_FILE" >/dev/null
    echo "[thp] restored: $(cat "$THP_FILE")"
}
trap restore_thp EXIT
trap 'exit 130' INT TERM

echo "$THP_MODE" | sudo tee "$THP_FILE" >/dev/null
echo "[thp] set: $(cat "$THP_FILE")"

# ---- sweep ----
first=1
for variant in "${VARIANTS[@]}"; do
    out="$RESULTS_ROOT/thp-$THP_MODE/$variant"
    mkdir -p "$out"
    : > "$out/failed.txt"

    runtimes="lind"
    if [[ "$BASELINE" == 1 && $first -eq 1 ]]; then
        runtimes="native wasmtime lind"
    fi
    first=0

    boot="$(lind_boot_for "$variant")"
    echo "[$variant] lind-boot: $boot"

    for bench in "${BENCHMARKS[@]}"; do
        echo "========================================"
        echo " [thp=$THP_MODE] [$variant] $bench  (runtimes: $runtimes)"
        echo "========================================"

        if LIND_INSTRUMENT="$variant" BENCH_RUNTIMES="$runtimes" LIND_BOOT_BIN="$boot" POLYBENCH_RESULTS_DIR="$out" \
            ./run_benchmark.sh "$bench" > "$out/$bench.log" 2>&1
        then
            echo "[PASS] $bench"
        else
            echo "[FAIL] $bench (see $out/$bench.log)"
            echo "$bench" >> "$out/failed.txt"
        fi
    done
done

echo
python3 "$SUITE_DIR/summarize_variants.py" "$RESULTS_ROOT/thp-$THP_MODE" \
    > "$RESULTS_ROOT/thp-$THP_MODE/summary.md"
echo "Summary: $RESULTS_ROOT/thp-$THP_MODE/summary.md"
echo "Logs: $RESULTS_ROOT/thp-$THP_MODE/<variant>/<bench>.log"
