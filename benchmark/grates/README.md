# Grate tests

Grate call overhead: native Linux vs Lind (no grate) vs Lind with grates.

| Path | Contents |
|---|---|
| [run_grate_eval.sh](run_grate_eval.sh) | Entry point: runs the full evaluation and summarizes it |
| [issue-1417/](issue-1417/README.md) | Method, findings, scripts, configs and the original raw data/results |
| [main-baseline/](main-baseline/README.md) | Per-grate test pass/fail and benchmark baseline on lind-wasm `main` |

## Run

```bash
cd ~/lind-wasm-apps/benchmark/grates
./run_grate_eval.sh                       # hop, fs, lmbench, nginx
PARTS="hop fs" ./run_grate_eval.sh        # subset
```

Each run writes `issue-1417/<timestamp>/` with `raw/`, `results/` (CSVs and
`tables.md`) and `progress.log`. Set `OUT=` to choose the directory.

| Env | Default | Meaning |
|---|---|---|
| `PARTS` | `hop fs lmbench nginx` | Which parts to run |
| `HOP_REPS` / `FS_REPS` / `NGINX_REPS` | 5 / 3 / 3 | Repeats per part (median is reported) |
| `LMB_N` | 5 | lmbench `-N` |
| `NGINX_SECS` | 15 | wrk duration per run |
| `GRATE_NATIVE_DIR` | `../build/grates/native` | Native binaries for the baseline |
| `LIND_BOOT_BIN` | `~/lind-wasm/build/lind-boot` | Lind runtime |

## Prerequisites

The script checks these first and lists anything missing.

- **Native side:** `build/grates/native/{micro,lmbench,nginx}`. These were
  built with gcc `-O2` from the same sources as the Lind builds.
  `micro/` also keeps the C sources.
- **Lind side** (in `~/lind-wasm/lindfs`):
  - `grates/*.cwasm`
  - `eval/{geteuid_<n>,fs_read,fs_write}.cwasm`
  - lmbench binaries in `bin/`
  - `usr/sbin/nginx` and `etc/nginx/nginx-bench.conf`
- `wrk`, `sudo`, `taskset`.

The microbenchmark `.grate` files in `../microbenchmarks/suite` are a separate,
lighter path. Run them with `python3 ../microbenchmarks/benchrunner.py`.
