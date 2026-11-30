#!/usr/bin/env bash
set -euo pipefail

# ----------------------------------------------------------------------
# Paths
# ----------------------------------------------------------------------

POLYBENCH_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
COMPILE_DIR="$POLYBENCH_ROOT/compile"
APPS_ROOT="$(cd "$POLYBENCH_ROOT/../.." && pwd -P)"

source "$COMPILE_DIR/lib.sh"
source "$APPS_ROOT/benchmark/scripts/benchmark_paths.sh"

BUILD_DIR="$APPS_ROOT/benchmark/build/polybench"
INTERMEDIATES="$BUILD_DIR/intermediates"
RESULT_DIR="${POLYBENCH_RESULTS_DIR:-$BENCHMARK_DIR/polybench/output}/memory-results"
RESULT_DIR="$(realpath -m -- "$RESULT_DIR")"

WASMTIME="${WASMTIME:-$HOME/tools/wasmtime-v44.0.0-x86_64-linux/wasmtime}"


# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------

BENCH_ARG="${1:-correlation}"

BENCH_CPU="${BENCH_CPU:-0}"
REPEATS="${BENCH_REPEATS:-10}"

mkdir -p "$RESULT_DIR"


# ----------------------------------------------------------------------
# Event groups
# ----------------------------------------------------------------------

BASELINE_EVENTS=(
    "cpu_core/cycles/"
    "cpu_core/instructions/"
    "cpu_core/branches/"
    "cpu_core/branch-misses/"
)

CACHE_EVENTS=(
    "cpu_core/l1d.replacement/"
    "cpu_core/l2_rqsts.references/"
    "cpu_core/l2_rqsts.miss/"
    "cpu_core/longest_lat_cache.reference/"
    "cpu_core/longest_lat_cache.miss/"
)

LOAD_EVENTS=(
    "cpu_core/mem_load_retired.l1_hit/"
    "cpu_core/mem_load_retired.l1_miss/"
    "cpu_core/mem_load_retired.l2_hit/"
    "cpu_core/mem_load_retired.l2_miss/"
    "cpu_core/mem_load_retired.l3_hit/"
    "cpu_core/mem_load_retired.l3_miss/"
)

TLB_EVENTS=(
    "cpu_core/dtlb_load_misses.stlb_hit/"
    "cpu_core/dtlb_load_misses.walk_completed/"
    "cpu_core/dtlb_load_misses.walk_active/"
)


# ----------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------

validate_run() {
    [[ "$REPEATS" =~ ^[1-9][0-9]*$ ]] ||
        die "BENCH_REPEATS must be a positive integer"

    command -v perf >/dev/null ||
        die "perf not found"

    command -v taskset >/dev/null ||
        die "taskset not found"

    [[ -x "$WASMTIME" ]] ||
        die "wasmtime not found: $WASMTIME"

    command -v lind_run >/dev/null ||
        die "lind_run not found"
}


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

join_events() {
    local IFS=,
    echo "$*"
}


event_supported() {
    local event="$1"

    perf stat \
        -e "$event" \
        -- \
        taskset -c "$BENCH_CPU" true \
        >/dev/null 2>&1
}


filter_supported_events() {
    local array_name="$1"
    local output_name="$2"

    local -n source_array="$array_name"
    local -n output_array="$output_name"

    output_array=()

    for event in "${source_array[@]}"; do
        if event_supported "$event"; then
            output_array+=("$event")
        else
            echo "[skip] unsupported event: $event"
        fi
    done
}


run_group() {
    local config="$1"
    local group="$2"
    local outfile="$3"
    local events="$4"
    shift 4

    echo
    echo "========================================"
    echo " $config - $group"
    echo "========================================"

    perf stat \
        -r "$REPEATS" \
        -e "$events" \
        -o "$outfile" \
        -- \
        "${PIN[@]}" \
        "$@"

    cat "$outfile"
}


run_group_sudo() {
    local config="$1"
    local group="$2"
    local outfile="$3"
    local events="$4"
    shift 4

    echo
    echo "========================================"
    echo " $config - $group"
    echo "========================================"

    local rc=0
    sudo -E perf stat \
        -r "$REPEATS" \
        -e "$events" \
        -o "$outfile" \
        -- \
        "${PIN[@]}" \
        "$@" || rc=$?

    if [[ -f "$outfile" ]]; then
        sudo chown -- "$(id -u):$(id -g)" "$outfile"
        chmod u+rw -- "$outfile"
    fi
    [[ "$rc" -eq 0 ]] || return "$rc"

    cat "$outfile"
}


run_all_passes() {
    local config="$1"
    local sudo_mode="$2"
    shift 2

    local runner="run_group"

    if [[ "$sudo_mode" == "1" ]]; then
        runner="run_group_sudo"
    fi

    if [[ "${#SUPPORTED_BASELINE[@]}" -gt 0 ]]; then
        "$runner" \
            "$config" \
            "baseline" \
            "$RESULT_DIR/$BENCH.$config.baseline.txt" \
            "$(join_events "${SUPPORTED_BASELINE[@]}")" \
            "$@"
    fi

    if [[ "${#SUPPORTED_CACHE[@]}" -gt 0 ]]; then
        "$runner" \
            "$config" \
            "cache" \
            "$RESULT_DIR/$BENCH.$config.cache.txt" \
            "$(join_events "${SUPPORTED_CACHE[@]}")" \
            "$@"
    fi

    if [[ "${#SUPPORTED_LOAD[@]}" -gt 0 ]]; then
        "$runner" \
            "$config" \
            "loads" \
            "$RESULT_DIR/$BENCH.$config.loads.txt" \
            "$(join_events "${SUPPORTED_LOAD[@]}")" \
            "$@"
    fi

    if [[ "${#SUPPORTED_TLB[@]}" -gt 0 ]]; then
        "$runner" \
            "$config" \
            "tlb" \
            "$RESULT_DIR/$BENCH.$config.tlb.txt" \
            "$(join_events "${SUPPORTED_TLB[@]}")" \
            "$@"
    fi
}


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

main() {
    resolve_benchmark "$BENCH_ARG" "$POLYBENCH_ROOT"

    validate_run

    PIN=()

    if [[ -n "$BENCH_CPU" ]]; then
        PIN=(taskset -c "$BENCH_CPU")
    fi

    [[ -x "$INTERMEDIATES/$BENCH.native" ]] ||
        die "Missing native binary. Run ./run_benchmark.sh $BENCH first."

    [[ -f "$INTERMEDIATES/$BENCH.cwasm" ]] ||
        die "Missing Wasmtime cwasm. Run ./run_benchmark.sh $BENCH first."

    echo
    echo "========================================"
    echo " Checking supported PMU events"
    echo "========================================"

    filter_supported_events BASELINE_EVENTS SUPPORTED_BASELINE
    filter_supported_events CACHE_EVENTS SUPPORTED_CACHE
    filter_supported_events LOAD_EVENTS SUPPORTED_LOAD
    filter_supported_events TLB_EVENTS SUPPORTED_TLB

    echo
    echo "========================================"
    echo " PolyBench PMU analysis"
    echo "========================================"
    echo "Benchmark : $BENCH"
    echo "Repeats   : $REPEATS"
    echo "CPU       : $BENCH_CPU"

    echo
    echo "Baseline events:"
    printf '  %s\n' "${SUPPORTED_BASELINE[@]}"

    echo
    echo "Cache events:"
    printf '  %s\n' "${SUPPORTED_CACHE[@]}"

    echo
    echo "Load events:"
    printf '  %s\n' "${SUPPORTED_LOAD[@]}"

    echo
    echo "TLB events:"
    printf '  %s\n' "${SUPPORTED_TLB[@]}"

    # ------------------------------------------------------------------
    # Native
    # ------------------------------------------------------------------

    run_all_passes \
        "native" \
        0 \
        "$INTERMEDIATES/$BENCH.native"

    # ------------------------------------------------------------------
    # Upstream Wasmtime
    # ------------------------------------------------------------------

    run_all_passes \
        "wasmtime" \
        0 \
        "$WASMTIME" run \
        --allow-precompiled \
        "$INTERMEDIATES/$BENCH.cwasm"

    # ------------------------------------------------------------------
    # Lind
    # ------------------------------------------------------------------

    run_all_passes \
        "lind" \
        1 \
        lind_run \
        --enable-fpcast \
        "/bin/$BENCH"

    echo
    echo "========================================"
    echo " Finished"
    echo "========================================"
    echo
    echo "Results saved under:"
    echo "  $RESULT_DIR"
    echo
    echo "Files:"
    echo "  $BENCH.native.baseline.txt"
    echo "  $BENCH.native.cache.txt"
    echo "  $BENCH.native.loads.txt"
    echo "  $BENCH.native.tlb.txt"
    echo
    echo "  $BENCH.wasmtime.baseline.txt"
    echo "  $BENCH.wasmtime.cache.txt"
    echo "  $BENCH.wasmtime.loads.txt"
    echo "  $BENCH.wasmtime.tlb.txt"
    echo
    echo "  $BENCH.lind.baseline.txt"
    echo "  $BENCH.lind.cache.txt"
    echo "  $BENCH.lind.loads.txt"
    echo "  $BENCH.lind.tlb.txt"
}


main "$@"
