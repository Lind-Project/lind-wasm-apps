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
# absolute path so sudo (which resets PATH) uses the same perf
PERF_BIN="$(command -v perf || echo perf)"


# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------

BENCH_ARG="${1:-gemm}"

BENCH_CPU="${BENCH_CPU:-0}"
REPEATS="${BENCH_REPEATS:-10}"
VERIFY_TIMEOUT="${BENCH_VERIFY_TIMEOUT:-60}"

DATASET="${POLYBENCH_DATASET:-LARGE_DATASET}"
OPT_LEVEL="${POLYBENCH_OPT_LEVEL:-2}"

LIND_WASM_ROOT="${LIND_WASM_ROOT:-$HOME/lind-wasm}"
WASMTIME="${WASMTIME:-$HOME/tools/wasmtime-v44.0.0-x86_64-linux/wasmtime}"

BUILD_DIR="$APPS_ROOT/benchmark/build/polybench"
INTERMEDIATES="$BUILD_DIR/intermediates"
RESULT_DIR="${POLYBENCH_RESULTS_DIR:-$BENCHMARK_DIR/polybench/output}"
RESULT_DIR="$(realpath -m -- "$RESULT_DIR")"
PROFILE_DIR="$RESULT_DIR/profiles"

# perf stat detail level:
#
#   0 = standard perf stat events
#   1 = + cache statistics
#   2 = + more detailed cache statistics
#   3 = + additional TLB/prefetch statistics where supported
#
# Start with 1. Higher levels depend more heavily on CPU/perf support.
PERF_DETAIL_LEVEL="${PERF_DETAIL_LEVEL:-1}"

# Optional explicit perf stat event list (comma separated). When set, it
# replaces the PERF_DETAIL_LEVEL -d flags. Useful for recording TLB
# behaviour, e.g. cpu_core/dTLB-load-misses/.
PERF_EVENTS="${PERF_EVENTS:-}"

# Which runtimes to build and measure (space separated subset of
# "native wasmtime lind").
BENCH_RUNTIMES="${BENCH_RUNTIMES:-native wasmtime lind}"

# Wasm instrumentation for the Lind build: none | asyncify | epoch | both.
# Consumed by compile/build_lind.sh.
export LIND_INSTRUMENT="${LIND_INSTRUMENT:-both}"

# lind-boot binary used for the Lind runs. Defaults to the saved copy of the
# stock build (lind-build-saved/lind-boot.stock) so ~/lind-wasm/build is never
# touched. Equivalent to `lind_run`: same preloads, run as root.
LIND_BOOT_BIN="${LIND_BOOT_BIN:-$POLYBENCH_ROOT/lind-build-saved/lind-boot.stock}"
LIND_RUN=("$LIND_BOOT_BIN" --preload env=/lib/libc.cwasm --preload env=/lib/libm.cwasm)

want() { [[ " $BENCH_RUNTIMES " == *" $1 "* ]]; }

# Set to 0 to skip the perf record profiling pass.
BENCH_PROFILE="${BENCH_PROFILE:-1}"


# ----------------------------------------------------------------------
# Validation
# ----------------------------------------------------------------------

validate_run() {
    [[ "$REPEATS" =~ ^[1-9][0-9]*$ ]] ||
        die "BENCH_REPEATS must be a positive integer"

    [[ "$PERF_DETAIL_LEVEL" =~ ^[0-3]$ ]] ||
        die "PERF_DETAIL_LEVEL must be 0, 1, 2, or 3"

    command -v perf >/dev/null ||
        die "perf not found"

    command -v taskset >/dev/null ||
        die "taskset not found"

    command -v timeout >/dev/null ||
        die "timeout not found"

    [[ -x "$WASMTIME" ]] ||
        die "wasmtime not found or not executable: $WASMTIME"

    [[ -x "$LIND_BOOT_BIN" ]] ||
        die "lind-boot not found or not executable: $LIND_BOOT_BIN"
}


# ----------------------------------------------------------------------
# Build
# ----------------------------------------------------------------------

build_all() {
    echo
    echo "========================================"
    echo " Building PolyBench configurations"
    echo "========================================"

    if want native; then
        "$COMPILE_DIR/build_native.sh" "$BENCH_ARG"
        echo
    fi

    if want wasmtime; then
        "$COMPILE_DIR/build_wasm.sh" "$BENCH_ARG"
        echo
    fi

    if want lind; then
        "$COMPILE_DIR/build_lind.sh" "$BENCH_ARG"
    fi
}


# ----------------------------------------------------------------------
# Lind staging
# ----------------------------------------------------------------------

stage_lind() {
    echo
    echo "[stage] installing Lind benchmark"

    "$APPS_ROOT/scripts/post_install.sh" \
        "${LINDFS_ROOT:-$LIND_WASM_ROOT/lindfs}" \
        "$BUILD_DIR" \
        stage
}


# ----------------------------------------------------------------------
# Lind verification
# ----------------------------------------------------------------------

verify_lind() {
    echo
    echo "[verify] Lind guest"

    if sudo -E timeout "$VERIFY_TIMEOUT" \
        "${PIN[@]}" \
        "${LIND_RUN[@]}" \
        --enable-fpcast \
        "/bin/$BENCH"
    then
        echo "[verify] Lind completed successfully"
    else
        local rc=$?

        if [[ "$rc" -eq 124 ]]; then
            die "Lind verification timed out after ${VERIFY_TIMEOUT}s"
        fi

        die "Lind verification failed with status $rc"
    fi
}


# ----------------------------------------------------------------------
# perf stat helpers
# ----------------------------------------------------------------------

build_perf_stat_args() {
    PERF_STAT_ARGS=(
        -r "$REPEATS"
    )

    if [[ -n "$PERF_EVENTS" ]]; then
        PERF_STAT_ARGS+=(-e "$PERF_EVENTS")
        return
    fi

    # perf stat -d:
    #   cache-references
    #   cache-misses
    #   L1-dcache statistics where supported
    #   LLC statistics where supported
    #
    # More -d flags request increasingly detailed cache/TLB events.
    case "$PERF_DETAIL_LEVEL" in
        0)
            ;;
        1)
            PERF_STAT_ARGS+=(-d)
            ;;
        2)
            PERF_STAT_ARGS+=(-d -d)
            ;;
        3)
            PERF_STAT_ARGS+=(-d -d -d)
            ;;
    esac
}


run_perf() {
    local label="$1"
    shift

    echo
    echo "========================================"
    echo " $label"
    echo "========================================"

    perf stat \
        "${PERF_STAT_ARGS[@]}" \
        -- \
        "${PIN[@]}" \
        "$@"
}


run_perf_sudo() {
    local label="$1"
    shift

    echo
    echo "========================================"
    echo " $label"
    echo "========================================"

    sudo -E "$PERF_BIN" stat \
        "${PERF_STAT_ARGS[@]}" \
        -- \
        "${PIN[@]}" \
        "$@"
}


# ----------------------------------------------------------------------
# perf record helpers
# ----------------------------------------------------------------------

print_profile_reports() {
    local outfile="$1"
    local use_sudo="${2:-0}"

    local PERF_CMD=(perf)

    if [[ "$use_sudo" -eq 1 ]]; then
        PERF_CMD=(sudo "$PERF_BIN")
    fi

    echo
    echo "----------------------------------------"
    echo " Inclusive profile (Children)"
    echo "----------------------------------------"
    echo

    "${PERF_CMD[@]}" report \
        -i "$outfile" \
        --stdio \
        --children \
        --sort comm,dso,symbol

    echo
    echo "----------------------------------------"
    echo " Exclusive profile (Self)"
    echo "----------------------------------------"
    echo

    "${PERF_CMD[@]}" report \
        -i "$outfile" \
        --stdio \
        --no-children \
        --sort comm,dso,symbol
}


run_perf_record() {
    local label="$1"
    local outfile="$2"
    shift 2

    echo
    echo "========================================"
    echo " Profiling: $label"
    echo "========================================"

    perf record \
        -e cpu_core/cycles/ \
        --call-graph dwarf \
        -o "$outfile" \
        -- \
        "${PIN[@]}" \
        "$@"

    echo
    echo "[profile] saved: $outfile"

    print_profile_reports "$outfile" 0
}


run_perf_record_sudo() {
    local label="$1"
    local outfile="$2"
    shift 2

    echo
    echo "========================================"
    echo " Profiling: $label"
    echo "========================================"

    local rc=0
    sudo -E "$PERF_BIN" record \
        -e cpu_core/cycles/ \
        --call-graph dwarf \
        -o "$outfile" \
        -- \
        "${PIN[@]}" \
        "$@" || rc=$?

    # perf creates root-owned recordings; make collected data readable by the caller.
    if [[ -f "$outfile" ]]; then
        sudo chown -- "$(id -u):$(id -g)" "$outfile"
        chmod u+rw -- "$outfile"
    fi
    [[ "$rc" -eq 0 ]] || return "$rc"

    echo
    echo "[profile] saved: $outfile"

    # recording is now owned by the caller; root perf report would refuse it
    print_profile_reports "$outfile" 0
}


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

main() {
    resolve_benchmark "$BENCH_ARG" "$POLYBENCH_ROOT"

    mkdir -p "$RESULT_DIR"
    # Sweeps capture their own per-configuration logs. A direct invocation also
    # saves its console/perf output without requiring shell redirection.
    if [[ "${BENCH_CAPTURE_LOG:-1}" == 1 ]]; then
        exec > >(tee "$RESULT_DIR/$BENCH.log") 2>&1
    fi

    validate_dataset "$DATASET"
    validate_opt_level "$OPT_LEVEL"
    validate_run

    PIN=()

    if [[ -n "$BENCH_CPU" ]]; then
        PIN=(taskset -c "$BENCH_CPU")
    fi

    build_perf_stat_args

    mkdir -p "$PROFILE_DIR"

    build_all
    if want lind; then
        stage_lind
        verify_lind
    fi

    echo
    echo "========================================"
    echo " PolyBench benchmark"
    echo "========================================"
    echo "Benchmark         : $BENCH"
    echo "Dataset           : $DATASET"
    echo "Opt level         : -O$OPT_LEVEL"
    echo "Repeats           : $REPEATS"
    echo "CPU               : ${BENCH_CPU:-unpinned}"
    echo "perf detail level : $PERF_DETAIL_LEVEL"
    echo "perf events       : ${PERF_EVENTS:-<default>}"
    echo "Runtimes          : $BENCH_RUNTIMES"
    echo "Lind instrument   : $LIND_INSTRUMENT"
    echo "THP enabled       : $(cat /sys/kernel/mm/transparent_hugepage/enabled)"

    # ------------------------------------------------------------------
    # perf stat
    # ------------------------------------------------------------------

    if want native; then
        run_perf \
            "Native ELF" \
            "$INTERMEDIATES/$BENCH.native"
    fi

    if want wasmtime; then
        run_perf \
            "Wasmtime" \
            "$WASMTIME" run \
            --allow-precompiled \
            "$INTERMEDIATES/$BENCH.cwasm"
    fi

    # Start perf with privileges so counters survive lind-boot's
    # privilege/sudo transition.
    if want lind; then
        run_perf_sudo \
            "Lind" \
            "${LIND_RUN[@]}" \
            --enable-fpcast \
            "/bin/$BENCH"
    fi


    if [[ "$BENCH_PROFILE" -eq 0 ]]; then
        echo
        echo "[profile] skipped (BENCH_PROFILE=0)"
        return
    fi

    # ------------------------------------------------------------------
    # perf record
    # ------------------------------------------------------------------

    echo
    echo "========================================"
    echo " PolyBench profiling"
    echo "========================================"

    if want native; then
        run_perf_record \
            "Native ELF" \
            "$PROFILE_DIR/$BENCH.native.perf.data" \
            "$INTERMEDIATES/$BENCH.native"
    fi

    if want wasmtime; then
        run_perf_record \
            "Wasmtime" \
            "$PROFILE_DIR/$BENCH.wasmtime.perf.data" \
            "$WASMTIME" run \
            --allow-precompiled \
            "$INTERMEDIATES/$BENCH.cwasm"
    fi

    if want lind; then
        run_perf_record_sudo \
            "Lind" \
            "$PROFILE_DIR/$BENCH.lind-$LIND_INSTRUMENT.perf.data" \
            "${LIND_RUN[@]}" \
            --enable-fpcast \
            "/bin/$BENCH"
    fi


    # ------------------------------------------------------------------
    # Summary / useful follow-up commands
    # ------------------------------------------------------------------

    echo
    echo "========================================"
    echo " Finished"
    echo "========================================"
    echo
    echo "Profiles:"
    echo "  $PROFILE_DIR/$BENCH.native.perf.data"
    echo "  $PROFILE_DIR/$BENCH.wasmtime.perf.data"
    echo "  $PROFILE_DIR/$BENCH.lind-$LIND_INSTRUMENT.perf.data"
    echo
    echo "Useful follow-up commands:"
    echo
    echo "  perf report -i $PROFILE_DIR/$BENCH.native.perf.data"
    echo
    echo "  perf report -i $PROFILE_DIR/$BENCH.wasmtime.perf.data"
    echo
    echo "  sudo perf report -i $PROFILE_DIR/$BENCH.lind-$LIND_INSTRUMENT.perf.data"
    echo
    echo "  perf annotate -i $PROFILE_DIR/$BENCH.wasmtime.perf.data"
    echo
}


main "$@"
