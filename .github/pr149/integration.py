"""Reuse the existing isolated CI database workflow; never use production data."""
import os
from pathlib import Path
import subprocess
import yaml

root = Path.cwd()
workflow = yaml.safe_load((root / '.github/workflows/ci.yml').read_text())
steps = workflow['jobs']['backend-unit']['steps']


def run_named(name):
    matches = [step for step in steps if step.get('name') == name]
    if len(matches) != 1:
        raise RuntimeError('Expected exactly one existing CI step: ' + name)
    step = matches[0]
    print('Running existing CI step:', name, flush=True)
    subprocess.run(['bash', '-euo', 'pipefail', '-c', step['run']],
                   cwd=root / step.get('working-directory', '.'),
                   env={**os.environ, **step.get('env', {})}, check=True, timeout=600)


try:
    run_named('Start disposable supplier integration database')
    run_named('Verify database startup, supplier transactions and customer workflows')
finally:
    run_named('Remove disposable supplier integration database')
