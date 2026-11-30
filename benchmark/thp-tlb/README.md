# THP / TLB test (madvise vs always)

Runs every PolyBench kernel (native, wasmtime and Lind) under each
transparent-huge-page mode, and records dTLB counters alongside time. The
PolyBench sources and `run_benchmark.sh` are shared from
[../polybench](../polybench/README.md).

| File | Purpose |
|---|---|
| [run_thp_sweep.sh](run_thp_sweep.sh) | Sweep: sets THP mode (sudo), runs benchmarks, restores THP on exit |
| [summarize_thp.py](summarize_thp.py) | Logs → `thp-summary.csv` / `thp-summary.md` (run automatically) |
| [plot_thp.py](plot_thp.py) | `thp-summary.csv` → `thp-<mode>.svg` |

## Run

```bash
cd ~/lind-wasm-apps/benchmark/thp-tlb
./run_thp_sweep.sh                         # modes: always madvise, all 30 kernels
THP_MODES=always ./run_thp_sweep.sh gemm   # one mode, one kernel
python3 plot_thp.py
```

| Env | Default | Meaning |
|---|---|---|
| `THP_MODES` | `always madvise` | THP modes to sweep |
| `BENCH_REPEATS` | 10 | `perf stat -r` |
| `PERF_EVENTS` | task-clock, page faults, cycles, instructions, cache-misses, dTLB loads/misses, page-walk counters | perf event list |
| `THP_RESULTS_DIR` | `thp-tlb/output` | Output root |

## Output

- `output/thp-<mode>/<bench>.log`
- `output/thp-<mode>/failed.txt`
- `output/thp-summary.{csv,md}`
- `output/thp-<mode>.svg`

Historical THP captures are in `../index/polybench/huge-pages/`.
