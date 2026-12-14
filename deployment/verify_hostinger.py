"""Read-only production checks for the RteQ Hostinger profile, run on the VPS."""
import argparse
import hashlib
from http.client import HTTPSConnection, HTTPException
import json
import re
import subprocess
import sys
from pathlib import Path

DOMAINS = ('rteqsolutions.com', 'www.rteqsolutions.com')
PROFILE = Path(__file__).resolve().parents[1] / 'docker-compose.hostinger.yml'
# Read only public build files. The staged volume and in-container layout are
# intentionally distinct. An unrelated old directory must never take precedence.
ASSETS = r"""
const fs = require('node:fs'), crypto = require('node:crypto');
const roots = ['/release/web','/tmp/rteq-frontend'].filter(p=>fs.existsSync(p+'/build/index.html'));
if (roots.length !== 1) throw Error('Expected exactly one frontend build');
process.chdir(roots[0]);
const revision = fs.readFileSync('.revision','utf8').trim();
const {entrypoints} = JSON.parse(fs.readFileSync('build/asset-manifest.json'));
const paths = ['/manifest.json','/rteq-sw.js','/brand/rteq-180.png',
  ...entrypoints.map(p=>'/'+p.replace(/^\/+/,''))];
const hashes = {};
for(const file of paths){
  if (!/^\/[a-zA-Z0-9._/-]+$/.test(file) || file.includes('..')) throw Error('Invalid asset path');
  hashes[file] = crypto.createHash('sha256').update(fs.readFileSync('build'+file)).digest('hex');
}
console.log(JSON.stringify({revision,hashes}));
"""


class VerificationError(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise VerificationError(reason)


def docker(*args):
    result = subprocess.run(['docker', *args], capture_output=True, text=True, timeout=20)
    require(result.returncode == 0, 'Docker check failed for ' + args[0])
    return result.stdout.strip()


def inspect(service, template):
    return docker('inspect', '--format', template, 'rteq-' + service + '-1')


RUNTIME_PACKAGES = {
    'mongo': 'mongo-server',
    'mongo-init': 'mongo-server',
    'scanner': 'scanner',
    'api': 'hostinger-python',
    'frontend': 'hostinger-node',
}


def reviewed_runtime_images(profile):
    """Read literal pins from this repository's reviewed, two-space profile.

    This is deliberately not a general YAML loader: aliases, interpolated pins,
    duplicate services/images and unsupported layouts fail verification. No
    Compose rendering (and therefore no production environment) is required.
    """
    lines = profile.splitlines()
    starts = [i for i, line in enumerate(lines) if line.rstrip() == 'services:']
    require(len(starts) == 1, 'Expected one reviewed services section')
    section = []
    for line in lines[starts[0] + 1:]:
        if line and not line.startswith((' ', '\t', '#')):
            break
        section.append(line)
    section = '\n'.join(section)
    headers = list(re.finditer(r'(?m)^  ([A-Za-z0-9_-]+):([^\n]*)$', section))
    images = {}
    for service, package in RUNTIME_PACKAGES.items():
        positions = [i for i, match in enumerate(headers) if match[1] == service]
        require(len(positions) == 1, service + ' reviewed service missing or ambiguous')
        index = positions[0]
        header = headers[index]
        require(not header[2].strip(), service + ' reviewed service layout unsupported')
        end = headers[index + 1].start() if index + 1 < len(headers) else len(section)
        values = re.findall(r'(?m)^    image:([^\n]*)$', section[header.end():end])
        require(len(values) == 1, service + ' reviewed image missing or ambiguous')
        image = values[0].strip()
        prefix = 'ghcr.io/mikecy-com/rteq-runtime-' + package + '@sha256:'
        require(re.fullmatch(re.escape(prefix) + '[0-9a-f]{64}', image),
                service + ' reviewed image must use its approved package and digest')
        images[service] = image
    require(images['mongo'] == images['mongo-init'], 'Reviewed MongoDB pins disagree')
    return images


def verify_runtime_images(images):
    """Check both the configured pin and the image actually used by each container.

    Resolve only images already present on the VPS. Never pull, build, retag or
    restart anything to make a verification failure disappear.
    """
    identities = {}
    for service, image in images.items():
        require(inspect(service, '{{.Config.Image}}') == image, service + ' image mismatch')
        if image not in identities:
            identity = docker('image', 'inspect', '--format', '{{.Id}}', image)
            require(re.fullmatch(r'sha256:[0-9a-f]{64}', identity),
                    service + ' local image identity unavailable')
            identities[image] = identity
        require(inspect(service, '{{.Image}}') == identities[image],
                service + ' running image identity mismatch')


def running_release(sha):
    for service in ('mongo', 'scanner', 'api', 'frontend'):
        status = inspect(service, '{{.State.Health.Status}} {{.RestartCount}}')
        require(status == 'healthy 0', service + ' has failed health checks or restarted')
    for service in ('source', 'mongo-init', 'media-init', 'private-files-init'):
        require(inspect(service, '{{.State.Status}} {{.State.ExitCode}}') == 'exited 0',
                service + ' did not finish successfully')
    verify_runtime_images(reviewed_runtime_images(PROFILE.read_text()))
    for service in ('api', 'frontend'):
        revision = inspect(service, '{{index .Config.Labels "com.rteq.release"}}')
        require(revision == sha, service + ' release label mismatch')
    volume = '{{range .Mounts}}{{if eq .Destination "/src"}}{{.Name}}{{end}}{{end}}'
    source = inspect('source', volume)
    require(source and all(inspect(s, volume) == source for s in ('api', 'frontend', 'mongo-init')),
            'Source volumes disagree')
    logs = docker('logs', '--tail', '12', 'rteq-source-1')
    require('RTEQ source ready ' + sha in logs.splitlines(), 'Source checkout mismatch')
    build = json.loads(docker('exec', 'rteq-frontend-1', 'node', '-e', ASSETS))
    require(build['revision'] == sha, 'Frontend build revision mismatch')
    files = build['hashes']
    for suffix in ('.js', '.css'):
        require(any(f.startswith('/static/') and f.endswith(suffix) for f in files),
                'Missing entry asset ' + suffix)
    return files


def request(host, route):
    connection = HTTPSConnection(host, timeout=12)
    try:
        connection.request('GET', route, headers={'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache'})
        response = connection.getresponse()
        data = response.read(8 * 1024 * 1024 + 1)
        require(0 < len(data) <= 8 * 1024 * 1024 and response.status == 200,
                f'{host}{route} unexpected status or size ({response.status})')
        return response.getheader('Content-Type', '').split(';')[0], data
    finally:
        connection.close()


def verify_public(host, files):
    kind, health = request(host, '/api/health')
    body = json.loads(health)
    require(kind == 'application/json' and isinstance(body, dict) and body.get('status') == 'ok'
            and body.get('service') == 'rteq-os', host + ' API response')
    for route in ('/', '/app', '/login'):
        kind, html = request(host, route)
        require(kind == 'text/html' and all(file.encode() in html for file in files if file.startswith('/static/')),
                host + route + ' serves the wrong app shell')
    for route, expected in files.items():
        kind, data = request(host, route)
        require(kind != 'text/html' and hashlib.sha256(data).hexdigest() == expected,
                host + route + ' build mismatch')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('revision')
    args = parser.parse_args()
    if not re.fullmatch('[a-f0-9]{40}', args.revision):
        parser.error('Supply the reviewed full Git commit')
    try:
        files = running_release(args.revision)
        for host in DOMAINS:
            verify_public(host, files)
            print(host, 'API, pages and public files verified')
        require(running_release(args.revision) == files, 'Release changed during verification')
        print('Verified', args.revision)
    except VerificationError as exc:
        sys.exit(str(exc))
    except (OSError, HTTPException, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as exc:
        # Never forward a response body or container diagnostics to a public log.
        sys.exit('Verification stopped due to ' + type(exc).__name__)


if __name__ == '__main__':
    main()
