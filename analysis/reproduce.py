"""Run five notebooks in a fresh local output directory without contacting the VM."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ANALYSIS = Path(__file__).resolve().parent
ROOT = ANALYSIS.parent
INPUT = ANALYSIS / 'input/vm8_aq_core_v2_20261211'


def verify_frozen_input():
    files = set()
    for line in (INPUT / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        expected, name = line.split(maxsplit=1)
        path = (INPUT / name).resolve()
        if not path.is_relative_to(INPUT) or path in files:
            raise ValueError(f'Invalid manifest entry: {name}')
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f'SHA-256 mismatch: {name}')
        files.add(path)
    if len(files) != 16:
        raise ValueError(f'Expected 16 frozen files, found {len(files)}')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--j4-only', action='store_true', help='Reproduce just the independent J4 analysis')
    args = cli.parse_args()
    verify_frozen_input()
    print('VM8_INPUT_SHA256=PASS 16/16', flush=True)
    notebooks = sorted((ANALYSIS / 'notebooks').glob('0[0-4]_*.ipynb'))
    if [p.name[:2] for p in notebooks] != [f'{i:02d}' for i in range(5)]:
        raise ValueError('Expected a unique notebook for each of J0..J4')
    if args.j4_only:
        notebooks = notebooks[-1:]
    run = ANALYSIS / '复现运行' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    executed = run / 'notebooks'
    executed.mkdir(parents=True)
    kernel = run / 'jupyter-data/kernels/aq-local'
    kernel.mkdir(parents=True)
    (kernel / 'kernel.json').write_text(json.dumps({
        'argv': [sys.executable, '-m', 'ipykernel_launcher', '-f', '{connection_file}'],
        'display_name': 'AQ local analysis', 'language': 'python'}), encoding='utf-8')
    env = dict(os.environ, AQ_ANALYSIS_OUTPUT=str(run / '输出结果'), JUPYTER_ALLOW_INSECURE_WRITES='1',
               JUPYTER_DATA_DIR=str(run / 'jupyter-data'), JUPYTER_CONFIG_DIR=str(run / 'jupyter-config'),
               JUPYTER_RUNTIME_DIR=str(run / 'jupyter-runtime'), IPYTHONDIR=str(run / 'ipython'),
               MPLCONFIGDIR=str(run / 'matplotlib'), LOKY_MAX_CPU_COUNT='4', PYTHONIOENCODING='utf-8',
               PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='4', OPENBLAS_NUM_THREADS='4', MKL_NUM_THREADS='4')
    print(f'Output: {run}', flush=True)
    for notebook in notebooks:
        command = [sys.executable, '-m', 'nbconvert', '--to', 'notebook', '--execute',
                   '--ExecutePreprocessor.kernel_name=aq-local', '--ExecutePreprocessor.timeout=600',
                   '--output-dir', str(executed), '--output', notebook.name, str(notebook)]
        log = run / (notebook.stem + '.log')
        with log.open('wb') as stream:
            result = subprocess.run(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode:
            print(f'FAILED: {notebook.name}; see {log}', file=sys.stderr)
            return result.returncode
        print(f'PASS: {notebook.name}', flush=True)
    print(f'LOCAL_REPRODUCE=PASS notebooks={len(notebooks)}', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
