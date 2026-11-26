"""Print bounded vulnerability identifiers only, not raw scanner reports."""
import json
import hashlib
import re
import sys
from pathlib import Path

def safe(value):
    return value if isinstance(value, str) and re.fullmatch(r'[a-zA-Z0-9@._/+~:<>= -]{1,160}', value) else '?'

def rows(tool, report):
    if tool == 'yarn':
        for record in report:
            if record.get('type') != 'auditAdvisory':
                continue
            advisory = record.get('data', {}).get('advisory', {})
            if advisory.get('severity') in ('high', 'critical'):
                ident = advisory.get('id')
                yield ' '.join(map(safe, [advisory.get('module_name'), advisory.get('severity'), str(ident) if type(ident) is int else None, advisory.get('vulnerable_versions'), advisory.get('patched_versions')]))
    elif tool == 'secrets':
        for item in report:
            commit = item.get('Commit', '')
            rule = item.get('RuleID', '')
            line = item.get('StartLine')
            path = item.get('File', '')
            if not re.fullmatch(r'[0-9a-f]{40,64}', commit) or not isinstance(path, str) or type(line) is not int:
                continue
            if not isinstance(rule, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', rule):
                rule = '?'
            yield f'commit={commit} rule={rule} line={line} path_sha256={hashlib.sha256(path.encode()).hexdigest()}'
    elif tool == 'grype':
        for match in report.get('matches', []):
            v = match.get('vulnerability', {})
            a = match.get('artifact', {})
            if v.get('severity', '').lower() in ('high', 'critical'):
                fixes = v.get('fix', {}).get('versions', [])
                yield ' '.join(map(safe, [v.get('id'), v.get('severity'), a.get('name'), a.get('version'), *fixes[:5]]))
    elif tool == 'npm':
        for name, v in report.get('vulnerabilities', {}).items():
            if v.get('severity') in ('high', 'critical'):
                fix = v.get('fixAvailable')
                yield ' '.join(map(safe, [name, v.get('severity'), v.get('range'), fix.get('version') if isinstance(fix, dict) else None]))
                for advisory in v.get('via', []):
                    if isinstance(advisory, dict):
                        source = advisory.get('source')
                        yield ' '.join(map(safe, [name, str(source) if type(source) is int else None, advisory.get('range')]))

def main():
    try:
        raw = Path(sys.argv[2]).read_text()
        report = [json.loads(line) for line in raw.splitlines() if line.strip()] if sys.argv[1] == 'yarn' else json.loads(raw)
        for row in sorted(set(rows(sys.argv[1], report)))[:500]:
            print('Finding:', row)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError):
        print('Diagnostic metadata unavailable.')

if __name__ == '__main__':
    main()
