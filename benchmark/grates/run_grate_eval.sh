#!/usr/bin/env bash
# Grate overhead evaluation entry point.
# Runs issue-1417/scripts/run_eval.sh (hop, fs, lmbench, nginx) and summarizes.
#
# Usage:
#   ./run_grate_eval.sh                      # all parts
#   PARTS="hop fs" ./run_grate_eval.sh       # subset
#   HOP_REPS=1 FS_REPS=1 NGINX_REPS=1 NGINX_SECS=3 LMB_N=1 ./run_grate_eval.sh   # quick pass
#
# Output: benchmark/grates/issue-1417/<timestamp>/{raw,results,progress.log}
# (override with OUT=...). See issue-1417/README.md for the method.
set -euo pipefail
HERE="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")" && pwd -P)"
exec bash "$HERE/issue-1417/scripts/run_eval.sh" "$@"
