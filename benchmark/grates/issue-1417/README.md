# Grate evaluation (lind-wasm #1417)

Grate call overhead on **lind-wasm `main`**, compared with native Linux and
with Lind without grates. The evaluation covers:
- the grate hop microbenchmark (`sys_geteuid` + geteuid grate, several loop counts),
- file-system microbenchmarks,
- lmbench,
- nginx.

Grates: strace, witness, fs-routing-clamp + imfs, fs-tee + imfs, and both
routing clamps with a no-op grate inside, to isolate the cost of routing alone.

## Key findings

- **One grate hop costs about 60 ns.** `geteuid` takes 60 ns native and 178 ns
  in Lind without a grate. With the call handled by the geteuid grate, it takes
  239 ns. The result is stable from 10⁴ to 10⁷ loops; 10³ loops adds warm-up
  noise.
- **A grate only costs anything on the syscalls it intercepts.** With witness
  or the clamps loaded, syscalls they don't touch run at Lind's normal speed.
  Examples: `getppid`, and `stat`/`fstat`/`open` under witness.
- **net-routing-clamp is nearly free.** nginx gets 65.8k req/s with it versus
  67.5k without, a 3% drop.
- **fs-routing-clamp is the expensive part of clamp + imfs.** It adds about
  0.6 µs to every file syscall, even one it doesn't route. Adding imfs on top
  changes little:

  | | nginx (req/s) | `open` (µs) | `pread` (ns) |
  |---|---|---|---|
  | fs-routing-clamp alone | 37.5k | 5.4 | 1,130 |
  | fs-routing-clamp + imfs | 37.7k | 5.2 | 1,500 |
  | Lind, no grate | 67.5k | 1.8 | 540 |

  For writes, imfs is faster than the host (`pwrite` 1.6 µs versus 1.9 µs
  for fs-routing-clamp alone), because the data stays in memory.
- **fs-tee + imfs is the most expensive composition:** 7.6–9.3 µs per
  `pread`/`pwrite`, 8–15× Lind without a grate, because every call runs
  through both stacks.
- **strace adds 1.5–5 µs per call.** That's the hop plus formatting and
  printing the trace. nginx drops to 0.44× Lind without a grate.
- **witness adds about 50 µs per `read`/`write`,** for an Ed25519 signature
  plus a flushed log write. Pipe and AF_UNIX round trips cost about 210 µs,
  because each one involves 4 signed calls. nginx drops to 0.23× Lind without
  a grate: 15.2k req/s, against about 66 µs per request, most of it signing
  the access-log write. witness doesn't intercept `pread`/`pwrite`/`recvfrom`/
  `writev`, so the fs microbenchmarks and nginx's socket I/O aren't signed.
- **Lind versus native, without grates:** nginx runs at 0.47× native.
  `fork+exit` is about 130× slower than native (9 ms versus 68 µs), with or
  without grates. Lind pipe bandwidth beats native (9.8 versus 6.7 GB/s),
  because Lind pipes are in-process.

## Setup

| | |
|---|---|
| lind-wasm | `f3f40d6` (`main`, includes #1403 threei strlen perf) |
| strace, witness, geteuid (C); fs-routing-clamp, net-routing-clamp (Rust) | lind-wasm-example-grates `769621f`, the last commit before #236 (64-bit returns needs an unmerged lind-wasm branch) |
| imfs (Rust) | `994da72`, before #231: newer imfs calls syscall 2004, which lind-wasm `main` doesn't have |
| fs-tee (Rust) | `f257b23` (unmerged branch `tee-grate`) |
| Machine | i9-12900K, P-cores only, Linux 6.8, gcc 11.4 for native builds |
| Native lmbench / nginx | same sources as the Lind builds (lind-wasm-apps), built with gcc `-O2`. nginx 1.15.7 with the same module set; both use `use poll;` (Lind's build is poll-only) |

**Method:**
- **Hop:** `taskset -c 0`, median of 5 runs per loop count.
- **fs:** `fs_read`/`fs_write` from `tests/benchmarks`, with paths moved to
  `/tmp` so the fs-routing-clamp configs route them, and 10⁵ loops.
  `taskset -c 0`, median of 3 runs.
- **lmbench:** `-N 5`, `taskset -c 2,3` (two hyperthreads of one core, for
  native and Lind alike).
- **nginx:** single worker, `master_process off`, access log to
  `/var/log/nginx/access.log`, pinned to CPU 4. Load from `wrk --latency -t2
  -c32 -d15s` on CPUs 6–7 against a 612 B page. Median of 3 runs.
- **fs-routing-clamp + imfs:** routes `/tmp` for the microbenchmarks and
  lmbench, and `/var/log/nginx` for nginx, so the access log stays in memory.
  Input files are preloaded with imfs `PRELOADS`.
- **Clamps with a no-op inner grate:** the geteuid grate sits inside the
  clamp. It handles none of the routed calls, so the measurement is routing
  cost only.

## Grate hop: `sys_geteuid` (ns per call)

| loops | Native | Lind (no grate) | Lind + geteuid grate | hop cost (grate − Lind) | grate / native |
|---|---|---|---|---|---|
| 1,000 | 58.0 | 177 | 266 | 89.0 | 4.59× |
| 10,000 | 59.0 | 187 | 242 | 55.0 | 4.10× |
| 100,000 | 59.0 | 178 | 239 | 61.0 | 4.05× |
| 1,000,000 | 60.0 | 178 | 239 | 61.0 | 3.98× |
| 10,000,000 | 60.0 | 179 | 239 | 60.0 | 3.98× |

## File system microbenchmark: `fs_read` (pread on /tmp, ns per call)

| Config | 1 B | 1024 B | 4096 B | 10240 B | vs native (4 KiB) | vs Lind (4 KiB) |
|---|---|---|---|---|---|---|
| Native Linux | 207 | 213 | 230 | 338 | 1.00× | 0.43× |
| Lind (no grate) | 510 | 522 | 541 | 646 | 2.35× | 1.00× |
| strace | 2,654 | 2,669 | 2,689 | 2,868 | 11.69× | 4.97× |
| witness | 517 | 522 | 543 | 646 | 2.36× | 1.00× |
| fs-routing-clamp (no-op inner) | 1,097 | 1,099 | 1,129 | 1,253 | 4.91× | 2.09× |
| fs-routing-clamp + imfs | 1,460 | 1,472 | 1,497 | 1,594 | 6.51× | 2.77× |
| fs-tee + imfs | 7,631 | 7,841 | 8,050 | 8,564 | 35.00× | 14.88× |

## File system microbenchmark: `fs_write` (pwrite on /tmp, ns per call)

| Config | 1 B | 1024 B | 4096 B | 10240 B | vs native (4 KiB) | vs Lind (4 KiB) |
|---|---|---|---|---|---|---|
| Native Linux | 432 | 323 | 332 | 557 | 1.00× | 0.28× |
| Lind (no grate) | 1,163 | 1,165 | 1,175 | 1,452 | 3.54× | 1.00× |
| strace | 4,112 | 4,043 | 4,933 | 5,264 | 14.86× | 4.20× |
| witness | 1,253 | 1,353 | 1,133 | 1,359 | 3.41× | 0.96× |
| fs-routing-clamp (no-op inner) | 2,356 | 2,085 | 1,867 | 2,088 | 5.62× | 1.59× |
| fs-routing-clamp + imfs | 1,590 | 1,593 | 1,622 | 1,724 | 4.89× | 1.38× |
| fs-tee + imfs | 8,746 | 8,761 | 9,165 | 9,265 | 27.61× | 7.80× |

## lmbench

Each cell: value (ratio vs native). Latency: lower is better. Bandwidth and files/s: higher is better.

| Test | unit | Native Linux | Lind (no grate) | strace | witness | fs-routing-clamp (no-op inner) | fs-routing-clamp + imfs |
|---|---|---|---|---|---|---|---|
| syscall (getppid) | µs | 0.06 | 0.13 (2.1×) | 1.88 (29.8×) | 0.12 (2.0×) | 0.12 (2.0×) | 0.13 (2.0×) |
| read /dev/zero | µs | 0.09 | 0.53 (6.2×) | 2.87 (33.5×) | 50.46 (587.5×) | 1.10 (12.8×) | 1.10 (12.8×) |
| write /dev/null | µs | 0.07 | 1.14 (16.0×) | 6.52 (91.3×) | 51.49 (721.1×) | 1.77 (24.8×) | 1.85 (25.9×) |
| stat | µs | 0.68 | 0.70 (1.0×) | 3.18 (4.7×) | 0.70 (1.0×) | 1.85 (2.7×) | 1.84 (2.7×) |
| fstat | µs | 0.16 | 0.38 (2.3×) | 2.48 (15.1×) | 0.39 (2.4×) | 0.96 (5.9×) | failed |
| open+close | µs | 1.45 | 1.84 (1.3×) | 6.64 (4.6×) | 1.86 (1.3×) | 5.42 (3.7×) | 5.22 (3.6×) |
| pipe latency | µs | 3.17 | 4.09 (1.3×) | 11.60 (3.7×) | 208 (65.4×) | 5.94 (1.9×) | 5.89 (1.9×) |
| AF_UNIX latency | µs | 3.62 | 5.38 (1.5×) | 12.62 (3.5×) | 210 (57.9×) | failed | failed |
| fork+exit | µs | 67.60 | 8,980 (132.8×) | 9,555 (141.3×) | 8,762 (129.6×) | 9,251 (136.9×) | 8,933 (132.2×) |
| pipe bandwidth | MB/s | 6,681 | 9,759 (0.7×) | 5,766 (1.2×) | 603 (11.1×) | 7,854 (0.9×) | 7,068 (0.9×) |
| file read bandwidth (16 MB) | MB/s | 20,713 | 9,633 (2.2×) | 6,943 (3.0×) | 1,123 (18.4×) | 8,605 (2.4×) | 8,705 (2.4×) |
| file create (0 KB) | files/s | 130,780 | 97,637 (1.3×) | 73,284 (1.8×) | 118,812 (1.1×) | 81,565 (1.6×) | 81,198 (1.6×) |
| file delete (0 KB) | files/s | 281,510 | 218,297 (1.3×) | 155,405 (1.8×) | 249,552 (1.1×) | 154,144 (1.8×) | 171,729 (1.6×) |

Ratios are slowdown vs native (for bandwidth/files/s: native ÷ value).

## nginx (static 612 B page, wrk -t2 -c32)

| Config | requests/s | vs native | vs Lind | avg latency (µs) | p99 latency (µs) | runs |
|---|---|---|---|---|---|---|
| Native Linux | 144,683 | 1.00 | 2.14 | 226 | 452 | 3 |
| Lind (no grate) | 67,528 | 0.47 | 1.00 | 476 | 890 | 3 |
| strace | 29,836 | 0.21 | 0.44 | 1,080 | 2,060 | 3 |
| witness | 15,225 | 0.11 | 0.23 | 2,110 | 4,010 | 3 |
| net-routing-clamp (no-op inner) | 65,823 | 0.45 | 0.97 | 495 | 910 | 3 |
| fs-routing-clamp (no-op inner) | 37,463 | 0.26 | 0.55 | 860 | 1,620 | 3 |
| fs-routing-clamp + imfs | 37,650 | 0.26 | 0.56 | 860 | 1,620 | 3 |


## Not covered, and why

| Item | Status |
|---|---|
| **in-toto grate** | Blocked on lind-wasm `main`. It needs the newer imfs (`--preload-shm --attest`), which calls runtime syscalls 2001/2004 (`no handler for syscall_num: 2001`). With the older imfs, in-toto starts but never runs the program. Witness is the per-syscall signing grate measured here instead. |
| **fs-tee in lmbench and nginx** | fs-tee hangs whenever the program forks; its own non-forking `exerciser` test passes. lmbench forks for every measurement, so fs-tee is measured only with the fs microbenchmarks. |
| **net-routing-clamp with a real inner grate** | nginx uses `recvfrom`/`writev`, which witness doesn't intercept, and strace inside the clamp still traces non-network syscalls. Only routing cost (no-op inner grate) is reported. |

## Bugs found

1. **fs-routing-clamp breaks `lat_unix`.** The run prints nothing at all and
   exits 0, even with an empty clamp (`%{ %}`). The same test runs fine under
   other grates.
2. **fs-routing-clamp + imfs: `fstat` on a file opened under the prefix fails
   with `EBADF`.** The fd comes from imfs, but `fstat` isn't routed to it.
3. **witness signs `openat` only.** Opens here use `open`, so file opens
   aren't signed.
4. **fs-tee hangs on fork.** See "Not covered" above.

## Layout

```
results/tables.md          all tables (generated)
results/*.csv              hop_geteuid_ns, fs_micro_ns, lmbench, nginx
raw/{hop,fs,lmbench,nginx} raw output of every run
scripts/run_eval.sh        runs everything (PARTS="hop fs lmbench nginx")
scripts/summarize.py       raw/ -> results/
scripts/strip_strace.py    removes strace-grate's trace lines from lmbench output
configs/                   nginx configs (Lind and native)
```

Re-running needs the grates built into `lindfs/grates/`, `witness.seed` in
lindfs, the microbenchmark `.cwasm` files in `lindfs/eval/`, and native builds
of lmbench, nginx and the microbenchmarks. `run_eval.sh` lists the paths it
expects. For strace's lmbench results, parse with `strip_strace.py`: strace
prints to the same stderr as lmbench, and its trace lines land in the middle
of lmbench's result lines.
