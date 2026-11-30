# Benchmark workspace

Benchmark suites, runners, historical results, build artifacts, archives, and the
Excel export now live physically in this directory.

| Location | Contents |
|---|---|
| [polybench/](polybench/) | PolyBench sources and runners; historical data in `results/`; new measurements in `output/` |
| [lmbench/](lmbench/) | lmbench sources, build helper, runner, and historical log; new logs in `output/` |
| [app-bench/](app-bench/) | Application timing harness and historical runs in `results/` |
| [applications/](applications/) | New timestamped application timing runs |
| [grates/](grates/) | Issue #1417 evaluation and main-branch baseline, including scripts, configs, reports, and raw data |
| [microbenchmarks/](microbenchmarks/) | Microbenchmark runner, C/grate suite, and cage-map Rust benchmark source |
| [build/](build/) | PolyBench/lmbench builds and profiles, lmbench state, and benchmark-specific Lind runtime variants |
| [archives/](archives/) | Five original result bundles |
| [exports/benchmark-data/](exports/benchmark-data/README.md) | Portable Excel-analysis snapshot with 16 CSV tables |
| [index/](index/README.md) | Experiment guides and alternate views of historical results |
| [catalog/](catalog/) | File/archive inventories and the consolidation record |
| [scripts/](scripts/) | Shared output helpers, catalog refresh, and export tools |
| [tests/](tests/) | Output-routing regression checks |

The consolidation preserved 34,574 regular files (about 13.3 GB) before updating
runner paths. Cross-filesystem copies were checksum-verified before removing the
old copies. See [consolidation.json](catalog/consolidation.json) for the move list.
The 17 restricted binary recordings are also physically here, although their
permissions still prevent reading them in this environment.

## Running from the application checkout

```bash
bash benchmark/polybench/run_benchmark.sh gemm
bash benchmark/polybench/run_all_benchmark.sh gemm atax
bash benchmark/lmbench/run_tests.sh
python3 benchmark/app-bench/run_app_bench.py bash grep
python3 benchmark/microbenchmarks/benchrunner.py fs_ sys_
make benchmark-polybench BENCH=gemm
```

`make lmbench`, `make polybench`, install targets, and `make test APP=lmbench`
use the consolidated locations. The shared application sysroot/toolchain stays
in the normal application build directory; the guest runtime still needs staged
binaries and input files inside lindfs.

Old suite, build, microbenchmark, home-directory report, and export paths remain
as compatibility links. The actual files are here. Application functional-test
suites and upstream dependency benchmarks remain with their owning projects;
the timing harness invokes those existing application tests.

## New output locations

Set `BENCHMARK_DIR` to override the output root. Relative overrides resolve
against the directory where you launch the command. Source files do not move
when you override the output root.

| Runner | Output under the selected root |
|---|---|
| PolyBench direct run / sweep | `polybench/output/`: logs, failure list, profiles, THP tables, variant summaries |
| PolyBench memory counters | `polybench/output/memory-results/` |
| lmbench standalone | `lmbench/output/<timestamp>/tests.log` |
| Application harness | `applications/<timestamp>/`: CSVs, raw replay data, suite logs and guest reports |
| Microbenchmarks | `microbenchmarks/<timestamp>/`: `results.csv`, `raw/`, native `build/` and `work/` |
| nginx / PostgreSQL / coreutils standalone | `<suite>/<timestamp>/` |
| Issue #1417 grate evaluation | `grates/issue-1417/<timestamp>/raw/` |
| Application packaging | `archives/app-bench-<run>.tar.gz` |

`POLYBENCH_RESULTS_DIR` selects a separate PolyBench experiment directory.
Explicit `--out`, `--output-dir`, `LOG_FILE`, and grate `OUT` options retain their
existing precedence. Historical `polybench/results/` is separate from new
`polybench/output/` so a new default run does not overwrite old captures.

The summary/plot tools use the same new default location:

```bash
python3 benchmark/polybench/summarize_thp.py
python3 benchmark/polybench/plot_thp.py
```

PostgreSQL regression files and nginx access/error logs are copied from lindfs
before cleanup. Application replay keeps them with the associated run.
Microbenchmarks always save CSV and raw stdout/stderr with exit metadata.
New privileged PolyBench recordings are returned to the invoking user's ownership.

## Inventories, exports, and checks

The original Excel export remains an unchanged snapshot. Start with its
[tables-index.csv](exports/benchmark-data/tables-index.csv). Refresh the current
catalog or make a new timestamped export with:

```bash
python3 benchmark/scripts/refresh_catalog.py
python3 benchmark/scripts/export_data.py
```

The catalog covers current sources/results/builds; exports have their own
manifests and are not indexed again as new measurements. Original archives and
historical captures retain their original configuration/path strings.

Output-routing checks use temporary fixtures, with no full Lind/perf workloads:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s benchmark/tests -v
```
