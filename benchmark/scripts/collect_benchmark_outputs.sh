#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/benchmark_paths.sh"
collect_benchmark_outputs "$@"
