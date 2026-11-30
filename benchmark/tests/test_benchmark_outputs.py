"""Output-routing checks; no real Lind, sudo, or performance workloads required."""
import contextlib
import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

APPS = Path(__file__).resolve().parents[2]
LIND = Path(os.environ.get('LIND_WASM_ROOT', APPS.parent / 'lind-wasm'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def executable(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('#!/usr/bin/env bash\n' + content)
    path.chmod(0o755)


def needs(path):
    """Skip a test whose script is not part of this checkout."""
    return unittest.skipUnless(Path(path).exists(), f'{path} not present')


MICRO = LIND / 'scripts/test/benchrunner.py'
APP_BENCH = APPS / 'benchmark/app-bench/run_app_bench.py'
PG_TEST = APPS / 'postgres/pg_grate_test.sh'


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='benchmark output ')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = dict(os.environ)
        for key in ('BENCHMARK_DIR', 'POLYBENCH_RESULTS_DIR', 'BENCH_CAPTURE_LOG'):
            self.env.pop(key, None)
        self.env['PYTHONDONTWRITEBYTECODE'] = '1'

    def shell_tree(self):
        apps = self.root / 'apps'
        (apps / 'benchmark/scripts').mkdir(parents=True)
        (apps / 'benchmark/polybench').mkdir()
        shutil.copy(APPS / 'benchmark/scripts/benchmark_paths.sh', apps / 'benchmark/scripts')
        return apps

    def test_sweep_default_and_relative_override_preserve_failure(self):
        apps = self.shell_tree()
        script = apps / 'benchmark/polybench/run_all_benchmark.sh'
        shutil.copy(APPS / 'benchmark/polybench/run_all_benchmark.sh', script)
        executable(apps / 'benchmark/polybench/run_benchmark.sh',
                   'echo "benchmark=$1 repeats=$BENCH_REPEATS"\n[[ "$1" != bad ]]\n')
        cmd = ['bash', str(script), 'good', 'bad']
        result = subprocess.run(cmd, cwd=self.root, env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 1)
        output = apps / 'benchmark/polybench/output'
        self.assertIn('repeats=10', (output / 'good.log').read_text())
        self.assertEqual((output / 'failed.txt').read_text(), 'bad\n')
        env = dict(self.env, BENCHMARK_DIR='custom results')
        subprocess.run(['bash', str(script), 'good'], cwd=self.root, env=env,
                       check=True, capture_output=True)
        self.assertTrue((self.root / 'custom results/polybench/output/good.log').is_file())
        self.assertFalse((self.root / 'results').exists())

    def test_direct_polybench_saves_console_without_redirection(self):
        apps = self.shell_tree()
        poly = apps / 'benchmark/polybench'
        shutil.copy(APPS / 'benchmark/polybench/run_benchmark.sh', poly)
        (poly / 'compile').mkdir()
        shutil.copy(APPS / 'benchmark/polybench/compile/lib.sh', poly / 'compile')
        (poly / 'sample.c').write_text('/* source resolved by runner */\n')
        executable(poly / 'compile/build_native.sh', 'exit 0\n')
        executable(self.root / 'tools/perf', 'echo "0.123 seconds time elapsed" >&2\n')
        env = dict(self.env, PATH=str(self.root / 'tools') + ':' + self.env['PATH'],
                   BENCH_RUNTIMES='native', BENCH_PROFILE='0', WASMTIME='/bin/true',
                   LIND_BOOT_BIN='/bin/true')
        subprocess.run(['bash', str(poly / 'run_benchmark.sh'), 'sample'],
                       cwd=self.root, env=env, check=True, capture_output=True)
        self.assertIn('0.123 seconds time elapsed',
                      (apps / 'benchmark/polybench/output/sample.log').read_text())

    def test_legacy_entrypoint_resolves_physical_benchmark_directory(self):
        apps = self.shell_tree()
        poly = apps / 'benchmark/polybench'
        shutil.copy(APPS / 'benchmark/polybench/run_all_benchmark.sh', poly)
        executable(poly / 'run_benchmark.sh', 'echo legacy-entrypoint\n')
        (apps / 'polybench').symlink_to('benchmark/polybench', target_is_directory=True)
        subprocess.run(['bash', str(apps / 'polybench/run_all_benchmark.sh'), 'sample'],
                       cwd=self.root, env=self.env, check=True, capture_output=True)
        self.assertEqual((poly / 'output/sample.log').read_text(), 'legacy-entrypoint\n')
        self.assertFalse((apps / 'benchmark/benchmark').exists())

    def test_plotter_legacy_path_reads_consolidated_results(self):
        apps = self.shell_tree()
        poly = apps / 'benchmark/polybench'
        thp = apps / 'benchmark/thp-tlb'
        thp.mkdir()
        shutil.copy(APPS / 'benchmark/thp-tlb/plot_thp.py', thp)
        (poly / 'plot_thp.py').symlink_to('../thp-tlb/plot_thp.py')
        (apps / 'polybench').symlink_to('benchmark/polybench', target_is_directory=True)
        output = thp / 'output'
        output.mkdir()
        with (output / 'thp-summary.csv').open('w', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['thp', 'benchmark', 'runtime', 'time_s', 'time_err_s', 'slowdown_vs_native'])
            for mode in ('always', 'madvise'):
                for runtime, seconds in [('native', 1), ('wasmtime', 1.5), ('lind', 2)]:
                    writer.writerow([mode, 'sample', runtime, seconds, 0.01, seconds])
        subprocess.run([sys.executable, str(apps / 'polybench/plot_thp.py')],
                       cwd=self.root, env=self.env, check=True, capture_output=True)
        self.assertTrue((output / 'thp-always.svg').is_file())
        self.assertTrue((output / 'thp-madvise.svg').is_file())

    def test_guest_reports_copied_as_regular_files_before_cleanup(self):
        guest = self.root / 'lindfs'
        (guest / 'tmp/benchmark-pg-regress/results').mkdir(parents=True)
        (guest / 'tmp/benchmark-pg-regress/results/query.out').write_text('query result\n')
        (guest / 'var/log/nginx').mkdir(parents=True)
        (guest / 'var/log/nginx/access.log').write_text('GET / 200\n')
        executable(self.root / 'tools/sudo', 'exec "$@"\n')
        env = dict(self.env, PATH=str(self.root / 'tools') + ':' + self.env['PATH'])
        out = self.root / 'collected'
        subprocess.run(['bash', str(APPS / 'benchmark/scripts/collect_benchmark_outputs.sh'),
                        str(guest), str(out), 'tmp/benchmark-pg-regress',
                        'var/log/nginx/access.log', 'missing.log'],
                       env=env, check=True, capture_output=True)
        shutil.rmtree(guest)
        self.assertEqual((out / 'var/log/nginx/access.log').read_text(), 'GET / 200\n')
        self.assertEqual((out / 'tmp/benchmark-pg-regress/results/query.out').read_text(), 'query result\n')
        self.assertFalse(any(p.is_symlink() for p in out.rglob('*')))

    @unittest.skipUnless(shutil.which('cc'), 'native compiler unavailable')
    @needs(MICRO)
    def test_microbenchmark_native_and_guest_output_saved_outside_lindfs(self):
        micro = load('micro_output_test', LIND / 'scripts/test/benchrunner.py')
        source = self.root / 'sources'
        source.mkdir()
        (source / 'bench.c').write_text('/* empty support fixture */\n')
        (source / 'sys_sample.c').write_text('#include <stdio.h>\nint main(void) { puts("sample\\t1\\t100\\t12"); }\n')
        tools = self.root / 'tools'
        executable(tools / 'lind_compile', 'exit 0\n')
        executable(tools / 'lind_run', "printf 'sample\\t1\\t100\\t25\\n'\n")
        micro.BENCH_DIR = source
        micro.LIND_TOOL_PATH = tools
        micro.BENCHMARK_DIR = self.root / 'benchmark'
        with patch.object(sys, 'argv', ['benchrunner', 'sys_sample']), contextlib.redirect_stdout(io.StringIO()):
            micro.main()
        run = next((micro.BENCHMARK_DIR / 'microbenchmarks').iterdir())
        with (run / 'results.csv').open() as stream:
            row = next(csv.DictReader(stream))
        self.assertEqual(row['LINUX (ns)'], '12 (1.000)')
        self.assertEqual(row['LIND (ns)'], '25 (2.083)')
        self.assertTrue((run / 'build/sys_sample').is_file())
        self.assertTrue((run / 'raw/lind-sys_sample.stdout').is_file())
        self.assertTrue((run / 'raw/native-sys_sample.stdout').is_file())

    @needs(MICRO)
    def test_failed_microbenchmark_keeps_output_and_exit_code(self):
        micro = load('micro_failure_test', LIND / 'scripts/test/benchrunner.py')
        prefix = self.root / 'raw/failed'
        result = micro.run_cmd([sys.executable, '-c',
                               'import sys; print("partial"); print("error", file=sys.stderr); sys.exit(7)'],
                              output_prefix=prefix)
        self.assertIsNone(result)
        self.assertEqual(Path(str(prefix) + '.stdout').read_text(), 'partial\n')
        self.assertEqual(json.loads(Path(str(prefix) + '.json').read_text())['returncode'], 7)

    def test_summary_tools_find_new_root_from_other_working_directory(self):
        out = self.root / 'data/thp-tlb/output/thp-always'
        out.mkdir(parents=True)
        (out / 'sample.log').write_text(' Native ELF\n Performance counter stats for native\n'
                                       '1.00 +- 0.01 seconds time elapsed\n'
                                       ' Lind\n Performance counter stats for lind\n'
                                       '2.00 +- 0.02 seconds time elapsed\n')
        env = dict(self.env, BENCHMARK_DIR='data')
        subprocess.run([sys.executable, str(APPS / 'benchmark/thp-tlb/summarize_thp.py')],
                       cwd=self.root, env=env, check=True, capture_output=True)
        with (out.parent / 'thp-summary.csv').open() as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 2)
        self.assertEqual(float(rows[1]['slowdown_vs_native']), 2)

    def test_variants_summary_reads_new_default_root(self):
        out = self.root / 'data/asyncify-epoch/output/thp-always'
        for variant, secs in (('none', '1.50'), ('both', '2.00')):
            (out / variant).mkdir(parents=True)
            (out / variant / 'sample.log').write_text(
                ' Lind\n Performance counter stats for lind\n'
                f'{secs} +- 0.01 seconds time elapsed\n')
        env = dict(self.env, BENCHMARK_DIR='data')
        result = subprocess.run([sys.executable, str(APPS / 'benchmark/asyncify-epoch/summarize_variants.py')],
                                cwd=self.root, env=env, check=True, capture_output=True, text=True)
        self.assertIn('sample', result.stdout)

    @needs(APP_BENCH)
    def test_application_report_routes_to_default_root(self):
        app = load('app_output_test', APPS / 'benchmark/app-bench/run_app_bench.py')
        app.BENCHMARK_DIR = self.root / 'benchmark'
        app.LIND_BOOT = Path('/bin/true')
        with patch.object(sys, 'argv', ['run_app_bench', '--phase', 'report', 'awk']), \
             patch.object(app.shutil, 'which', return_value='/bin/true'), \
             patch.object(app.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)), \
             patch.object(app, 'make_shadow_root'), \
             patch.object(app, 'phase_report', return_value=[]), \
             patch.object(app, 'write_summary') as summary, contextlib.redirect_stdout(io.StringIO()):
            app.main()
        output = summary.call_args.args[0]
        self.assertEqual(output.parent, app.BENCHMARK_DIR / 'applications')

    @needs(PG_TEST)
    def test_postgres_failure_collects_regression_files_before_cleanup(self):
        guest = self.root / 'runtime/lindfs'
        (guest / 'bin').mkdir(parents=True)
        (guest / 'regress').mkdir()
        for binary in ('initdb', 'postgres', 'psql', 'pg_regress'):
            (guest / 'bin' / (binary + '.cwasm')).touch()
        (guest / 'regress/serial_schedule').write_text('test: sample\n')
        executable(self.root / 'tools/sudo', 'exec "$@"\n')
        executable(self.root / 'tools/lind-wasm',
                   'if [[ "$*" == *run_pg.sh* ]]; then\n'
                   '  grep -q -- "--outputdir=/tmp/benchmark-pg-regress" "$TEST_GUEST_ROOT/run_pg.sh" || exit 99\n'
                   '  mkdir -p "$TEST_GUEST_ROOT/tmp/benchmark-pg-regress/results"\n'
                   '  echo diagnostic > "$TEST_GUEST_ROOT/tmp/benchmark-pg-regress/regression.diffs"\n'
                   '  echo row > "$TEST_GUEST_ROOT/tmp/benchmark-pg-regress/results/sample.out"\n'
                   '  exit 7\n'
                   'fi\n')
        env = dict(self.env, PATH=str(self.root / 'tools') + ':' + self.env['PATH'],
                   LIND_WASM_ROOT=str(guest.parent), TEST_GUEST_ROOT=str(guest),
                   BENCHMARK_DIR=str(self.root / 'benchmark'))
        result = subprocess.run(['bash', str(APPS / 'postgres/pg_grate_test.sh'), '--test', 'regress'],
                                cwd=self.root, env=env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        run = next((self.root / 'benchmark/postgres').iterdir())
        self.assertEqual((run / 'tmp/benchmark-pg-regress/regression.diffs').read_text(), 'diagnostic\n')
        self.assertEqual((run / 'tmp/benchmark-pg-regress/results/sample.out').read_text(), 'row\n')
        self.assertFalse((guest / 'tmp/benchmark-pg-regress').exists())
        self.assertTrue((run / 'run.log').is_file())


if __name__ == '__main__':
    unittest.main()
