# Asyncify / epoch on-off test

Runs PolyBench on Lind under each wasm instrumentation variant. Host THP is
set to `always` by default, so the results measure compute cost rather than
4 KB page-walk cost. The PolyBench sources and `run_benchmark.sh` are shared
from [../polybench](../polybench/README.md).

| Variant | wasm-opt flags | lind-boot used |
|---|---|---|
| `none` | none | `~/lind-wasm/build/lind-boot-no-epoch-no-asyncify` |
| `asyncify` | `--asyncify` | `~/lind-wasm/build/lind-boot-no-epoch` |
| `epoch` | `--epoch-injection` | `~/lind-wasm/build/lind-boot-no-asyncify` |
| `both` | `--epoch-injection --asyncify` (stock) | `../polybench/lind-build-saved/lind-boot.stock` |

| File | Purpose |
|---|---|
| [build_variants.sh](build_variants.sh) | Builds the three non-stock lind-boot runtimes (skips existing ones) |
| [run_variants.sh](run_variants.sh) | Sweep over variants × benchmarks |
| [summarize_variants.py](summarize_variants.py) | Logs → `summary.md` (run automatically) |

## Run

```bash
cd ~/lind-wasm-apps/benchmark/asyncify-epoch
./build_variants.sh                  # once
./run_variants.sh all                # all four variants, all 30 kernels
./run_variants.sh none epoch gemm    # subset
```

| Env | Default | Meaning |
|---|---|---|
| `THP_MODE` | `always` | Host THP mode for the run (`always` or `madvise`) |
| `BASELINE` | 1 | Also measure native + wasmtime, once, with the first variant |
| `BENCH_REPEATS` | 10 | `perf stat -r` |
| `BENCH_VERIFY_TIMEOUT` | 60 | Seconds before a hung Lind verify run is killed |
| `LIND_BOOT_<VARIANT>` | see table | Override a runtime |
| `VARIANT_RESULTS_DIR` | `asyncify-epoch/output` | Output root |

## Output

- `output/thp-<mode>/<variant>/<bench>.log`
- `output/thp-<mode>/<variant>/failed.txt`
- `output/thp-<mode>/summary.md`

Historical results are in `~/polybench_asyncify_epoch_result.tar.gz` and in
`../index/polybench/instrumentation/`.
