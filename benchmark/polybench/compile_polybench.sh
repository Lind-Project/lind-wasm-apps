#!/usr/bin/env bash
set -euo pipefail
POLYBENCH_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
for runtime in native wasm lind; do
    bash "$POLYBENCH_ROOT/compile/build_${runtime}.sh" "${1:-gemm}"
done
