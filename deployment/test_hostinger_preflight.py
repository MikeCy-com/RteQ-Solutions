"""Exercise release checks using a Docker stand-in. No daemon or credentials."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/'deployment/preflight-hostinger.sh'
SHA='fa'*20


@unittest.skipUnless(os.name=='posix','Linux VPS contract')
class ReleaseCheck(unittest.TestCase):
    def run_check(self, ref=SHA, failure='', project=None):
        with tempfile.TemporaryDirectory() as directory:
            docker=Path(directory)/'docker'
            docker.write_text("""#!/bin/sh
echo "$*" >> "$CALLS"
case "$*" in
 *' config --quiet') [ "$FAIL" != config ] ;;
 *' pull') [ "$FAIL" != pull ] ;;
 *' run '*)
   [ "$FAIL" != source ] || exit 1
   [ "$FAIL" != mismatch ] || exit 0
   echo "RTEQ candidate $SHA" ;;
esac
""")
            docker.chmod(0o700)
            calls=Path(directory)/'calls'
            calls.touch()
            env=dict(os.environ,PATH=directory+':'+os.environ['PATH'],CALLS=str(calls),FAIL=failure,SHA=SHA)
            env.pop('RTEQ_PROJECT_DIR', None)
            if project:
                env['RTEQ_PROJECT_DIR'] = project
            result=subprocess.run(['bash',str(SCRIPT),ref],env=env,capture_output=True,text=True,timeout=10)
            commands=calls.read_text()
            self.assertNotRegex(commands,r'\b(up|down|restart|stop|prune)\b')
            return result,commands

    def test_live_project_lock(self):
        import fcntl
        with tempfile.TemporaryDirectory() as project:
            result,commands=self.run_check(project=project)
            self.assertEqual((result.returncode,commands),(2,''))
            (Path(project)/'.env').write_text('PRIVATE=do-not-print')
            with (Path(project)/'.deployment.lock').open('w') as active:
                fcntl.flock(active,fcntl.LOCK_EX)
                result,commands=self.run_check(project=project)
                self.assertEqual((result.returncode,commands),(1,''))
            result,commands=self.run_check(project=project)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('--env-file '+project+'/.env',commands)
            self.assertNotIn('do-not-print',result.stdout+result.stderr+commands)

    def test_isolated_probe(self):
        result,commands=self.run_check()
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('run --rm --no-deps',commands)
        self.assertIn('RTEQ_PREFLIGHT_ONLY=1',commands)
        self.assertIn('RTEQ_SOURCE_REF='+SHA,commands)

    def test_failures_stop_before_release(self):
        for failure in ('config','pull','source','mismatch'):
            with self.subTest(failure=failure):
                result,commands=self.run_check(failure=failure)
                self.assertNotEqual(result.returncode,0)
                if failure in ('config','pull'):
                    self.assertNotIn(' run ',commands)
        result,commands=self.run_check(ref='main')
        self.assertEqual(result.returncode,2)
        self.assertEqual(commands,'')

    def test_probe_never_resets_live_checkout(self):
        source=(ROOT/'docker-compose.hostinger.yml').read_text().split('\n  mongo:',1)[0]
        self.assertLess(source.index('repo=/tmp/candidate'),source.index('git init'))
        self.assertLess(source.index('git cat-file'),source.index('git reset'))
        self.assertLess(source.index('then exit 0; fi'),source.index('git reset'))

class PublicationPatch(unittest.TestCase):
    def test_patch_requires_matching_scan_and_publication(self):
        from mongo_release_patch import PACKAGE, patch
        compose = (ROOT / 'docker-compose.hostinger.yml').read_text()
        digest = 'sha256:' + 'b'*64
        proof = dict(source_commit=SHA, target='mongo-server', platform='linux/amd64', high=0,
                     critical=0, digest=digest, private_ref=PACKAGE + digest, report_sha256='1'*64)
        diff = patch(compose, proof, SHA)
        self.assertEqual(diff.count('+    image: ' + PACKAGE + digest),2)
        for changes in (dict(high=1),dict(critical=1),dict(private_ref='other'),dict(source_commit='0'*40)):
            with self.assertRaises(ValueError):
                patch(compose,{**proof,**changes},SHA)
        with self.assertRaises(ValueError):
            patch(compose.replace('  mongo-init:', '  other:'),proof,SHA)


class PostRelease(unittest.TestCase):
    def test_build_reader_uses_expected_layout_and_hashes(self):
        import hashlib
        import json
        import verify_hostinger as verify
        with tempfile.TemporaryDirectory() as directory:
            release = Path(directory)
            (release/'.revision').write_text(SHA)
            build = release/'build'
            (build/'static').mkdir(parents=True)
            (build/'brand').mkdir()
            (build/'asset-manifest.json').write_text(json.dumps({'entrypoints':['static/a.js','static/a.css']}))
            for file in ('index.html','static/a.js','static/a.css','rteq-sw.js','manifest.json','brand/rteq-180.png'):
                (build/file).write_text(file)
            code = verify.ASSETS.replace("['/release/web','/tmp/rteq-frontend']", json.dumps([directory]))
            output = subprocess.check_output(['node','-e',code],text=True,timeout=10)
            result = json.loads(output)
            self.assertEqual(result['revision'], SHA)
            self.assertEqual(result['hashes']['/static/a.js'], hashlib.sha256(b'static/a.js').hexdigest())

    def test_release_checks_reject_mixed_containers(self):
        import json
        import re
        import verify_hostinger as verify
        from unittest.mock import patch
        pin = re.search(r'image: (ghcr.io/[^ ]*mongo-server@sha256:[a-f0-9]{64})',
                        verify.PROFILE.read_text()).group(1)
        files = {'/static/js/main.js': 'a', '/static/css/main.css': 'b'}

        def inspect(service, template):
            if 'Health' in template:
                return 'healthy 0'
            if 'ExitCode' in template:
                return 'exited 0'
            if 'Image' in template:
                return pin
            if 'Labels' in template:
                return SHA
            if 'Mounts' in template:
                return 'release-source'
            self.fail(template)

        def docker(command, *args):
            if command == 'logs':
                return 'RTEQ source ready ' + SHA
            self.assertEqual(command, 'exec')
            return json.dumps({'revision': SHA, 'hashes': files})

        with patch.object(verify,'docker',docker), patch.object(verify,'inspect',inspect):
            self.assertEqual(verify.running_release(SHA), files)
            for service,field,value in [
                ('frontend','Labels','old'), ('api','Mounts','previous-source'),
                ('mongo-init','Image','old'), ('scanner','Health','healthy 1'),
                ('source','ExitCode','exited 1')
            ]:
                def stale(name, template):
                    return value if name == service and field in template else inspect(name,template)
                with self.subTest(service=service), patch.object(verify,'inspect',stale):
                    with self.assertRaises(verify.VerificationError):
                        verify.running_release(SHA)

    def test_public_checks_require_actual_release_bytes(self):
        import hashlib
        import verify_hostinger as verify
        from unittest.mock import patch
        files = {'/static/main.js': hashlib.sha256(b'new').hexdigest()}
        responses = {
            '/api/health': ('application/json', b'{"service":"rteq-os","status":"ok"}'),
            '/static/main.js': ('application/javascript', b'new')
        }

        def request(host, route):
            return responses.get(route, ('text/html', b'<script src="/static/main.js"></script>'))

        with patch.object(verify,'request',request):
            verify.verify_public('example.test', files)
            for endpoint, bad in [
                ('/app',('text/html', b'old shell')),
                ('/static/main.js',('application/javascript', b'old')),
                ('/api/health',('application/json', b'{"status":"error"}'))
            ]:
                with self.subTest(endpoint=endpoint), patch.dict(responses,{endpoint:bad}):
                    with self.assertRaises(verify.VerificationError):
                        verify.verify_public('example.test', files)
