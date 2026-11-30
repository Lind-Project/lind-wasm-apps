#!/usr/bin/env bash
# Source before changing directory so relative overrides use the caller's cwd.
BENCHMARK_SOURCE_DIR="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/.." && pwd -P)"
BENCHMARK_DIR="$(realpath -m -- "${BENCHMARK_DIR:-$BENCHMARK_SOURCE_DIR}")"
export BENCHMARK_DIR

# Copy selected guest outputs before a runner cleans up lindfs. No guest paths
# are moved: callers decide whether to clean them up after a successful copy.
collect_benchmark_outputs() {
    local guest_root="$1" output_root="$2" rel src dst
    shift 2
    for rel in "$@"; do
        case "$rel" in
            /*|..|../*|*/../*|*/..) echo "Invalid guest output path: $rel" >&2; return 1 ;;
        esac
        src="$guest_root/$rel"
        [[ -e "$src" ]] || continue
        dst="$output_root/$rel"
        mkdir -p "$(dirname -- "$dst")" || return
        sudo cp -aT -- "$src" "$dst" || return
        sudo chown -hR -- "$(id -u):$(id -g)" "$dst" || return
        chmod -R u+rwX -- "$dst" || return
    done
}

# The /usr/bin/perf wrapper refuses to run when linux-tools for the exact
# running kernel is missing (e.g. after a host kernel update). If so, use the
# newest installed linux-tools perf that does run; same-series builds work.
if ! perf --version >/dev/null 2>&1; then
    for _perf in $(ls -d /usr/lib/linux-tools/*/perf 2>/dev/null | sort -rV); do
        if "$_perf" --version >/dev/null 2>&1; then
            PATH="$(dirname -- "$_perf"):$PATH"; export PATH
            echo "[benchmark] perf for $(uname -r) not installed; using $_perf" >&2
            break
        fi
    done
    unset _perf
fi
