"""One-off, branch-scoped PR preparation; never updates a Git ref or deploys."""
import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import urllib.request

ROOT = Path.cwd()
BUNDLE = ROOT / '.github/pr149'
BASE = '599e0dbfb54e3d4682f5f6ea7462f8f77b615684'
BRANCH = 'codex/fix-shipment-notification-customer-scope'
REPO = 'MikeCy-com/RteQ-Solutions'
MANIFEST = json.loads((BUNDLE / 'manifest.json').read_text())
for extra_path in sorted(BUNDLE.glob('extra-*.json')):
    extra = json.loads(extra_path.read_text())
    for name, sha in extra.get('source_blob_sha1', {}).items():
        if name in MANIFEST['source_blob_sha1'] and MANIFEST['source_blob_sha1'][name] != sha:
            raise RuntimeError('Conflicting source hash: ' + name)
        MANIFEST['source_blob_sha1'][name] = sha
    for name, changes in extra.get('replacements', {}).items():
        MANIFEST['replacements'].setdefault(name, []).extend(changes)
    MANIFEST['new_files'].extend(extra.get('new_files', []))

def git(*args):
    return subprocess.check_output(['git', *args], text=True).strip()

def guard():
    if os.environ.get('GITHUB_REPOSITORY') != REPO or os.environ.get('GITHUB_REF') != 'refs/heads/' + BRANCH:
        raise RuntimeError('This preparation is limited to the existing PR #149 branch')
    if git('rev-parse', 'HEAD') != os.environ['GITHUB_SHA']:
        raise RuntimeError('Unexpected checkout')
    subprocess.run(['git', 'merge-base', '--is-ancestor', BASE, 'HEAD'], check=True)
    changed = git('diff', '--name-only', BASE, 'HEAD').splitlines()
    if not changed or any(not (p.startswith('.github/pr149/') or p == '.github/workflows/pr149-prepare.yml') for p in changed):
        raise RuntimeError('Application source changed since reviewed base')

def patch():
    guard()
    if git('status', '--porcelain', '--untracked-files=all'):
        raise RuntimeError('Expected a clean checkout')
    planned = {}
    for name, changes in MANIFEST['replacements'].items():
        path = ROOT / name
        before = path.read_bytes()
        sha = hashlib.sha1(f'blob {len(before)}\0'.encode() + before).hexdigest()
        if sha != MANIFEST['source_blob_sha1'][name]:
            raise RuntimeError('Source hash mismatch: ' + name)
        text = before.decode('utf-8')
        for change in changes:
            pairs = list(dict.fromkeys([(change['old'], change['new']),
                (change['old'].replace('\n', '\r\n'), change['new'].replace('\n', '\r\n'))]))
            if sum(text.count(old) for old, _ in pairs) != 1:
                raise RuntimeError('Patch fragment mismatch: ' + name)
            old, new = next((old, new) for old, new in pairs if text.count(old) == 1)
            text = text.replace(old, new, 1)
        planned[name] = text.encode('utf-8')
    for name in MANIFEST['new_files']:
        if (ROOT / name).exists():
            raise RuntimeError('New file exists: ' + name)
        planned[name] = (BUNDLE / 'payload' / name).read_bytes()
    for name, data in planned.items():
        if name.endswith('.py'):
            compile(data, name, 'exec')
    for name, data in planned.items():
        (ROOT / name).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / name).write_bytes(data)
    # Preserve the repository's existing mixed LF/CRLF file without treating
    # its CR line terminators as newly introduced trailing spaces.
    subprocess.run(['git', '-c', 'core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol', 'diff', '--check'], check=True)
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in planned.items()}
    (Path(os.environ['RUNNER_TEMP']) / 'pr149-source-hashes.json').write_text(json.dumps(hashes))
    print('Applied hash-checked changes to', len(planned), 'files in disposable runner only', flush=True)

def existing_step(prefix):
    import yaml
    workflow = yaml.safe_load((ROOT / '.github/workflows/ci.yml').read_text())
    matches = [step for step in workflow['jobs']['backend-unit']['steps'] if step.get('run', '').startswith(prefix)]
    if len(matches) != 1:
        raise RuntimeError('Expected exactly one existing CI step: ' + prefix)
    step = matches[0]
    subprocess.run(shlex.split(step['run']), cwd=ROOT / step.get('working-directory', '.'), check=True)

def propose():
    guard()
    hashes = json.loads((Path(os.environ['RUNNER_TEMP']) / 'pr149-source-hashes.json').read_text())
    for name, expected in hashes.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError('Test run changed proposed source: ' + name)
    # The token is used only for Git objects in this repository. No ref updates,
    # workflow dispatch, deployment or application secret access occurs here.
    token = os.environ['GH_TOKEN']
    def api(path, body=None):
        req = urllib.request.Request('https://api.github.com/repos/' + REPO + '/' + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
                     'Content-Type': 'application/json', 'X-GitHub-Api-Version': '2022-11-28'})
        with urllib.request.urlopen(req, timeout=60) as response:
            return json.load(response)
    head = os.environ['GITHUB_SHA']
    if api('git/ref/heads/' + BRANCH)['object']['sha'] != head:
        raise RuntimeError('Branch moved; refusing to propose against stale source')
    names = list(MANIFEST['replacements']) + MANIFEST['new_files']
    tree = []
    for name in names:
        data = (ROOT / name).read_bytes()
        blob = api('git/blobs', {'content': base64.b64encode(data).decode(), 'encoding': 'base64'})
        tree.append({'path': name, 'mode': '100644', 'type': 'blob', 'sha': blob['sha']})
    # Start from the application tree BEFORE the temporary preparation files.
    # Thus the final commit automatically removes all one-off helper files.
    result = api('git/trees', {'base_tree': git('rev-parse', BASE + '^{tree}'), 'tree': tree})
    commit = api('git/commits', {
        'message': 'fix(notifications): enforce live order access on every shipment channel',
        'tree': result['sha'], 'parents': [head]})
    report = {'base_commit': head, 'reviewed_source': BASE, 'commit_sha': commit['sha'],
              'tree_sha': result['sha'], 'files': tree, 'ref_updated': False}
    (ROOT / 'pr149-proposal.json').write_text(json.dumps(report, indent=2) + '\n')
    print('PR149_PROPOSED_COMMIT=' + commit['sha'], flush=True)
    print('No branch was updated. Connector review and compare-and-swap publication are required.', flush=True)

if __name__ == '__main__':
    mode = sys.argv[1]
    if mode == 'apply': patch()
    elif mode == 'dependencies':
        existing_step('python -m pip install')
        subprocess.run(['sudo', 'apt-get', 'update', '-qq'], check=True)
        subprocess.run(['sudo', 'apt-get', 'install', '-y', '--no-install-recommends', 'fonts-dejavu-core'], check=True)
    elif mode == 'test': existing_step('python -m pytest -c tests/pytest_ai.ini tests/test_release_quality.py')
    elif mode == 'propose': propose()
    else: raise SystemExit('Unknown preparation mode')
