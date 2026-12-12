"""Produce a reviewable diff from the private publication job. Never deploy or edit a checkout."""
import difflib
import json
from pathlib import Path
import re
import sys

FILE = 'docker-compose.hostinger.yml'
PACKAGE = 'ghcr.io/mikecy-com/rteq-runtime-mongo-server@'


def patch(compose, proof, sha):
    digest = proof.get('digest', '')
    if (not re.fullmatch('[0-9a-f]{40}', sha) or proof.get('source_commit') != sha
            or proof.get('target') != 'mongo-server' or proof.get('platform') != 'linux/amd64'
            or not re.fullmatch('sha256:[0-9a-f]{64}', digest)
            or proof.get('private_ref') != PACKAGE + digest
            or proof.get('high') != 0 or proof.get('critical') != 0
            or not re.fullmatch('[0-9a-f]{64}', proof.get('report_sha256', ''))):
        raise ValueError('Missing or inconsistent MongoDB publication evidence')
    refs = re.findall(r'(?m)^    image: ' + re.escape(PACKAGE) + r'(sha256:[0-9a-f]{64})$', compose)
    if len(refs) != 2 or refs[0] != refs[1]:
        raise ValueError('Both MongoDB services must start at the same reviewed pin')
    for service in ('mongo','mongo-init'):
        block = compose.split('\n  ' + service + ':\n', 1)
        if len(block) != 2 or ('    image: ' + PACKAGE + refs[0]) not in re.split(r'\n  \S', block[1], maxsplit=1)[0]:
            raise ValueError('Missing expected MongoDB service')
    updated = compose.replace('    image: ' + PACKAGE + refs[0], '    image: ' + proof['private_ref'])
    return ''.join(difflib.unified_diff(compose.splitlines(True), updated.splitlines(True),
                                       fromfile='a/'+FILE, tofile='b/'+FILE))


if __name__ == '__main__':
    print(patch(Path(FILE).read_text(), json.loads(Path(sys.argv[1]).read_text()), sys.argv[2]), end='')
