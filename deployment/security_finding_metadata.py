"""Print bounded vulnerability identifiers only, not raw scanner reports."""
import json
import re
import sys
from pathlib import Path

def safe(value):
    return value if isinstance(value, str) and re.fullmatch(r'[a-zA-Z0-9@._/+~:<>= -]{1,160}', value) else '?'

def rows(tool, report):
    if tool == 'grype':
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
        report = json.loads(Path(sys.argv[2]).read_text())
        for row in sorted(set(rows(sys.argv[1], report)))[:500]:
            print('Finding:', row)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, IndexError):
        print('Diagnostic metadata unavailable.')

if __name__ == '__main__':
    main()
