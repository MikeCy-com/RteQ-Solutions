"""Export tested file identities for the authorized GitHub connector to publish.

No network calls, credentials, branch writes, commits or deployment here.
"""
import hashlib
import json
import os
from pathlib import Path
import prepare

prepare.guard()
root = Path.cwd()
hashes = json.loads((Path(os.environ['RUNNER_TEMP']) / 'pr149-source-hashes.json').read_text())
names = list(prepare.MANIFEST['replacements']) + prepare.MANIFEST['new_files']
if set(names) != set(hashes):
    raise RuntimeError('Tested file manifest changed')
files = []
for name in names:
    data = (root / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != hashes[name]:
        raise RuntimeError('Tests modified proposed source: ' + name)
    sha = hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest()
    files.append({'path': name, 'mode': '100644', 'type': 'blob', 'sha': sha})
    target = root / 'pr149-proposal' / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
report = {'base_commit': os.environ['GITHUB_SHA'], 'reviewed_source': prepare.BASE,
          'base_tree_sha': prepare.git('rev-parse', prepare.BASE + '^{tree}'),
          'files': files, 'ref_updated': False}
(root / 'pr149-proposal' / 'proposal.json').write_text(json.dumps(report, indent=2) + '\n')
print('PR149_VALIDATED_FILES=' + json.dumps(report), flush=True)
print('No branch changed. Publication remains an explicit connector operation.', flush=True)
