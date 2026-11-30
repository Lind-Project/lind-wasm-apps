#!/usr/bin/env bash
set -euo pipefail

# Build the lind-boot runtimes that run_variants.sh needs, using the
# lind-wasm Makefile targets. The stock build (build/lind-boot) is not touched.
#
#   asyncify -> build/lind-boot-no-epoch
#   epoch    -> build/lind-boot-no-asyncify
#   none     -> build/lind-boot-no-epoch-no-asyncify
#   both     -> ../polybench/lind-build-saved/lind-boot.stock (already saved)
#
# Usage:
#   ./build_variants.sh                 # build all three
#   ./build_variants.sh no-epoch        # build one
#   FORCE=1 ./build_variants.sh         # rebuild even if the binary exists
#
# Env: LIND_WASM_ROOT (default ~/lind-wasm), plus FDTABLES_IMPL / NO_LOGGING /
# LIND_ASYNCIFY_SETJMP, which are passed through to make.

LIND_WASM_ROOT="${LIND_WASM_ROOT:-$HOME/lind-wasm}"
TARGETS=("$@")
[[ ${#TARGETS[@]} -gt 0 ]] || TARGETS=(no-epoch no-asyncify no-epoch-no-asyncify)

for t in "${TARGETS[@]}"; do
    case "$t" in
        no-epoch|no-asyncify|no-epoch-no-asyncify) ;;
        *) echo "unknown target: $t (want no-epoch, no-asyncify or no-epoch-no-asyncify)" >&2; exit 2 ;;
    esac
    bin="$LIND_WASM_ROOT/build/lind-boot-$t"
    if [[ -x "$bin" && "${FORCE:-0}" != 1 ]]; then
        echo "[skip] $bin exists (FORCE=1 to rebuild)"
        continue
    fi
    echo "[build] make lind-boot-$t"
    make -C "$LIND_WASM_ROOT" "lind-boot-$t"
done
