#!/usr/bin/env bash
# Grate overhead evaluation (lind-wasm issue #1417).
# Native vs Lind (no grate) vs Lind + grate configurations, for:
#   hop    : sys_geteuid microbenchmark, geteuid grate, several loop counts
#   fs     : fs_read / fs_write microbenchmarks (pread/pwrite on /tmp)
#   lmbench: syscall, IPC, process and file-system latency/bandwidth
#   nginx  : static page throughput with wrk
# Raw outputs go to $OUT/raw/<part>/; summarize.py runs at the end and writes $OUT/results/.
#
# Native binaries come from $GRATE_NATIVE_DIR (default benchmark/build/grates/native):
#   micro/   fs_read fs_write geteuid_<n>    lmbench/  lat_* bw_*    nginx/  install prefix
# Lind side needs lindfs/grates/*.cwasm, lindfs/eval/*.cwasm, lmbench in lindfs/bin and nginx.
set -uo pipefail

E="$(cd "$(dirname "$0")" && pwd)"
LW="${LIND_WASM_ROOT:-$HOME/lind-wasm}"
LF="$LW/lindfs"
APPS="${LIND_APPS_ROOT:-$HOME/lind-wasm-apps}"
BENCHMARK_DIR="$(realpath -m -- "${BENCHMARK_DIR:-$APPS/benchmark}")"
OUT="$(realpath -m -- "${OUT:-$BENCHMARK_DIR/grates/issue-1417/$(date -u +%Y%m%d-%H%M%S-%N)}")"
PARTS="${PARTS:-hop fs lmbench nginx}"
LIND_CMD=(timeout -s KILL 600 "${LIND_BOOT_BIN:-$LW/build/lind-boot}" --preload env=/lib/libc.cwasm --preload env=/lib/libm.cwasm)
NATIVE_ROOT="$(realpath -m -- "${GRATE_NATIVE_DIR:-$BENCHMARK_DIR/build/grates/native}")"
NATIVE_BIN="$NATIVE_ROOT/micro"
NATIVE_LMB="$NATIVE_ROOT/lmbench"
NATIVE_NGX="$NATIVE_ROOT/nginx"
NATIVE_TMP="$OUT/native-tmp"
HOP_REPS="${HOP_REPS:-5}"; FS_REPS="${FS_REPS:-3}"; NGINX_REPS="${NGINX_REPS:-3}"; LMB_N="${LMB_N:-5}"
NGINX_SECS="${NGINX_SECS:-15}"

mkdir -p "$OUT/raw" "$NATIVE_TMP"
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$OUT/progress.log"; }

# ---------------------------------------------------------------- preflight
missing=()
need() { [[ -e "$1" ]] || missing+=("$1"); }
need "${LIND_CMD[4]}"
for g in geteuid-grate strace-grate witness-grate fs-routing-clamp imfs-grate fs-tee-grate net-routing-clamp; do need "$LF/grates/$g.cwasm"; done
if [[ " $PARTS " == *" hop "* ]]; then for n in 1000 10000 100000 1000000 10000000; do need "$NATIVE_BIN/geteuid_$n"; need "$LF/eval/geteuid_$n.cwasm"; done; fi
if [[ " $PARTS " == *" fs "* ]]; then for b in fs_read fs_write; do need "$NATIVE_BIN/$b"; need "$LF/eval/$b.cwasm"; done; fi
if [[ " $PARTS " == *" lmbench "* ]]; then for b in lat_syscall lat_pipe lat_unix lat_proc bw_pipe bw_file_rd lat_fs; do need "$NATIVE_LMB/$b"; need "$LF/bin/$b"; done; fi
if [[ " $PARTS " == *" nginx "* ]]; then need "$NATIVE_NGX/sbin/nginx"; need "$LF/usr/sbin/nginx"; need "$LF/etc/nginx/nginx-bench.conf"; command -v wrk >/dev/null || missing+=(wrk); fi
if [[ ${#missing[@]} -gt 0 ]]; then printf 'missing: %s\n' "${missing[@]}" >&2; exit 1; fi
log "out: $OUT  parts: $PARTS"
reset() { sudo rm -f "$LF/tmp/witness.log"; sudo pkill -9 -x lind-boot 2>/dev/null; true; }

GE=grates/geteuid-grate.cwasm
declare -A G=(
  [lind]=""
  [geteuid]="$GE"
  [strace]="grates/strace-grate.cwasm"
  [witness]="grates/witness-grate.cwasm"
  [fsclamp]="grates/fs-routing-clamp.cwasm --prefix /tmp %{ $GE %}"
  [clamp_imfs]="grates/fs-routing-clamp.cwasm --prefix /tmp %{ grates/imfs-grate.cwasm %}"
  [tee_imfs]="grates/fs-tee-grate.cwasm %{ grates/imfs-grate.cwasm %}"
)

# ---------------------------------------------------------------- hop
if [[ " $PARTS " == *" hop "* ]]; then
  d="$OUT/raw/hop"; mkdir -p "$d"; log "hop: start"
  for n in 1000 10000 100000 1000000 10000000; do
    for r in $(seq 1 "$HOP_REPS"); do
      taskset -c 0 "$NATIVE_BIN/geteuid_$n" > "$d/native.$n.$r.txt" 2>&1
      reset
      # shellcheck disable=SC2086
      for c in lind geteuid; do sudo -E taskset -c 0 "${LIND_CMD[@]}" ${G[$c]} "/eval/geteuid_$n.cwasm" > "$d/$c.$n.$r.txt" 2>&1; done
    done
  done; log "hop: done"
fi

# ---------------------------------------------------------------- fs
if [[ " $PARTS " == *" fs "* ]]; then
  d="$OUT/raw/fs"; mkdir -p "$d"; log "fs: start"
  for b in fs_read fs_write; do
    for r in $(seq 1 "$FS_REPS"); do
      taskset -c 0 "$NATIVE_BIN/$b" > "$d/native.$b.$r.txt" 2>&1
      for c in lind strace witness fsclamp clamp_imfs tee_imfs; do
        reset
        # shellcheck disable=SC2086
        sudo -E taskset -c 0 "${LIND_CMD[@]}" ${G[$c]} "/eval/$b.cwasm" 2>/dev/null | grep -a -E '^(Read|Write)' > "$d/$c.$b.$r.txt"
      done
    done
  done; log "fs: done"
fi

# ---------------------------------------------------------------- lmbench
if [[ " $PARTS " == *" lmbench "* ]]; then
  d="$OUT/raw/lmbench"; mkdir -p "$d"; log "lmbench: start"
  # input files: host side for native, lindfs side for Lind (plus a /dev/zero lindfs lacks)
  echo hi > "$NATIVE_TMP/lat_file"; head -c 16M /dev/urandom > "$NATIVE_TMP/bw_file"; mkdir -p "$NATIVE_TMP/fsdir"
  sudo cp "$NATIVE_TMP/lat_file" "$NATIVE_TMP/bw_file" "$LF/tmp/"
  sudo dd if=/dev/zero of="$LF/dev/zero" bs=1M count=64 status=none
  PRE="--env PRELOADS=/tmp/lat_file=tmp/lat_file:/tmp/bw_file=tmp/bw_file"
  # name|args (TMP is replaced by the per-runtime tmp dir)
  TESTS=(
    "null|lat_syscall -N $LMB_N null"
    "read|lat_syscall -N $LMB_N read"
    "write|lat_syscall -N $LMB_N write"
    "stat|lat_syscall -N $LMB_N stat TMP/lat_file"
    "fstat|lat_syscall -N $LMB_N fstat TMP/lat_file"
    "open|lat_syscall -N $LMB_N open TMP/lat_file"
    "pipe|lat_pipe -N $LMB_N"
    "unix|lat_unix -N $LMB_N"
    "fork|lat_proc -N $LMB_N fork"
    "bw_pipe|bw_pipe -N $LMB_N"
    "bw_file_rd|bw_file_rd -N $LMB_N 16m io_only TMP/bw_file"
    "fs|lat_fs -N 1 TMP"
  )
  FILTER='^(Simple|Pipe|AF_UNIX|Process|[0-9.]+ [0-9.]+$|[0-9]+k[[:space:]])'
  for t in "${TESTS[@]}"; do
    name="${t%%|*}"; args="${t#*|}"
    a_native="${args//TMP/$NATIVE_TMP}"; a_lind="${args//TMP//tmp}"
    # shellcheck disable=SC2086
    taskset -c 2,3 "$NATIVE_LMB"/$a_native 2>&1 >/dev/null | grep -a -E "$FILTER" > "$d/native.$name.txt"
    for c in lind strace witness fsclamp clamp_imfs; do
      reset; env_args=""; [[ "$c" == clamp_imfs ]] && env_args="$PRE"
      # shellcheck disable=SC2086
      # strace-grate's trace shares stderr with lmbench and splits its result lines
      sudo -E taskset -c 2,3 "${LIND_CMD[@]}" $env_args ${G[$c]} /bin/$a_lind 2>&1 >/dev/null \
        | python3 -I "$E/strip_strace.py" | grep -a -E "$FILTER" > "$d/$c.$name.txt"
    done
    log "lmbench: $name done"
  done
  sudo rm -f "$LF/dev/zero" "$LF/tmp/lat_file" "$LF/tmp/bw_file"; rm -rf "$NATIVE_TMP"
fi

# ---------------------------------------------------------------- nginx
if [[ " $PARTS " == *" nginx "* ]]; then
  d="$OUT/raw/nginx"; mkdir -p "$d"; log "nginx: start"
  waitport() { for _ in $(seq 1 300); do curl -s -o /dev/null -m 1 "http://127.0.0.1:$1/" && return 0; sleep 0.2; done; return 1; }
  sudo touch "$LF/tmp/empty_log"
  NG_PRE="--env PRELOADS=/var/log/nginx/error.log=tmp/empty_log:/var/log/nginx/access.log=tmp/empty_log"
  declare -A NG=(
    [lind]=""
    [strace]="grates/strace-grate.cwasm"
    [witness]="grates/witness-grate.cwasm"
    [netclamp]="grates/net-routing-clamp.cwasm --ports 8080-8080 %{ $GE %}"
    [fsclamp]="grates/fs-routing-clamp.cwasm --prefix /var/log/nginx %{ $GE %}"
    [clamp_imfs]="$NG_PRE grates/fs-routing-clamp.cwasm --prefix /var/log/nginx %{ grates/imfs-grate.cwasm %}"
  )
  bench() { taskset -c 6,7 wrk --latency -t2 -c32 -d"${NGINX_SECS}s" "http://127.0.0.1:$1/" > "$2" 2>&1; }
  # native config is generated from the template so the install can live anywhere
  mkdir -p "$NATIVE_NGX/logs-bench"
  sed -e "s#@PREFIX@#$NATIVE_NGX#g" -e "s#@HTML_ROOT@#$LF/var/www/html#g" \
      "$E/../configs/nginx-bench.native.conf" > "$NATIVE_NGX/conf/nginx-bench.conf"
  for r in $(seq 1 "$NGINX_REPS"); do
    "$NATIVE_NGX/sbin/nginx" -p "$NATIVE_NGX/" -c "$NATIVE_NGX/conf/nginx-bench.conf" &
    taskset -p -c 4 $! >/dev/null; waitport 8081 && bench 8081 "$d/native.$r.txt"; pkill -x nginx; sleep 1
    : > "$NATIVE_NGX/logs-bench/access.log"
    for c in lind strace witness netclamp fsclamp clamp_imfs; do
      reset; sudo truncate -s 0 "$LF/var/log/nginx/access.log"
      # shellcheck disable=SC2086
      sudo -E taskset -c 4 "${LIND_CMD[@]}" ${NG[$c]} /usr/sbin/nginx -c /etc/nginx/nginx-bench.conf > /dev/null 2>&1 &
      if waitport 8080; then bench 8080 "$d/$c.$r.txt"; else echo "DID NOT START" > "$d/$c.$r.txt"; fi
      reset; sleep 1
    done
    log "nginx: rep $r done"
  done
  sudo truncate -s 0 "$LF/var/log/nginx/access.log"; sudo rm -f "$LF/tmp/empty_log"
fi
reset; log "runs done"
python3 -I "$E/summarize.py" "$OUT" && log "results: $OUT/results"
