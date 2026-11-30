# PolyBench test

PolyBench/C kernels, built and timed for native, wasmtime and Lind with
`perf stat`. This folder also holds the shared core that
[../thp-tlb](../thp-tlb/README.md) and
[../asyncify-epoch](../asyncify-epoch/README.md) call.

| File | Purpose |
|---|---|
| [run_benchmark.sh](run_benchmark.sh) | One kernel: build, verify output, `perf stat`, optional `perf record` |
| [run_all_benchmark.sh](run_all_benchmark.sh) | All 30 kernels (or a list), writes `failed.txt` |
| [run_memory_perf.sh](run_memory_perf.sh) | Memory and cache counter groups for one kernel |
| [compile_polybench.sh](compile_polybench.sh), [compile/](compile/) | Native / wasm / Lind builds |
| `lind-build-saved/lind-boot.stock` | Saved stock runtime used for Lind runs |
| `linear-algebra/`, `medley/`, `stencils/`, `datamining/`, `utilities/` | PolyBench sources |
| `results/`, `history/` | Historical captures (not overwritten) |

The `run_thp_sweep.sh`, `run_variants.sh` and `summarize_*` / `plot_thp.py`
entries here are links to their new folders, so old commands still work.

## Run

```bash
cd ~/lind-wasm-apps/benchmark/polybench
./run_benchmark.sh gemm
./run_all_benchmark.sh               # all 30
./run_all_benchmark.sh gemm atax
```

| Env | Default | Meaning |
|---|---|---|
| `BENCH_REPEATS` | 10 | `perf stat -r` |
| `BENCH_RUNTIMES` | `native wasmtime lind` | Runtimes to measure |
| `BENCH_PROFILE` | 1 | 0 skips the `perf record` pass |
| `POLYBENCH_DATASET` | `LARGE_DATASET` | PolyBench dataset size |
| `LIND_INSTRUMENT` | `both` | Wasm instrumentation for the Lind build |
| `LIND_BOOT_BIN` | `lind-build-saved/lind-boot.stock` | Lind runtime |
| `POLYBENCH_RESULTS_DIR` | `polybench/output` | Output root |

Output: `output/<bench>.log`, `output/failed.txt`, `output/profiles/`,
`output/memory-results/`.
