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
        profile = verify.PROFILE.read_text()
        packages = {'mongo':'mongo-server', 'mongo-init':'mongo-server',
                    'api':'hostinger-python', 'frontend':'hostinger-node', 'scanner':'scanner'}
        pins = {service:re.search(r'image: (ghcr.io/[^ ]*' + package + r'@sha256:[a-f0-9]{64})',
                                  profile).group(1) for service, package in packages.items()}
        identity = 'sha256:' + 'c'*64
        files = {'/static/js/main.js': 'a', '/static/css/main.css': 'b'}

        def inspect(service, template):
            if 'Health' in template:
                return 'healthy 0'
            if 'ExitCode' in template:
                return 'exited 0'
            if template == '{{.Config.Image}}':
                return pins[service]
            if template == '{{.Image}}':
                return identity
            if 'Labels' in template:
                return SHA
            if 'Mounts' in template:
                return 'release-source'
            self.fail(template)

        def docker(command, *args):
            if command == 'image':
                self.assertEqual(args[:3], ('inspect', '--format', '{{.Id}}'))
                self.assertIn(args[3], pins.values())
                return identity
            if command == 'logs':
                return 'RTEQ source ready ' + SHA
            self.assertEqual(command, 'exec')
            return json.dumps({'revision': SHA, 'hashes': files})

        with patch.object(verify,'docker',docker), patch.object(verify,'inspect',inspect):
            self.assertEqual(verify.running_release(SHA), files)
            for service,field,value in [
                ('frontend','Labels','old'), ('api','Mounts','previous-source'),
                ('mongo-init','Image','old'), ('scanner','Health','healthy 1'),
                ('source','ExitCode','exited 1'),
                ('api','Config.Image','old'), ('frontend','Config.Image','old'),
                ('scanner','Config.Image','old'), ('frontend','{{.Image}}','sha256:'+'d'*64)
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


class RuntimeImages(unittest.TestCase):
    """Read-only deployment evidence: valid labels/health cannot excuse stale images."""

    def setUp(self):
        import json
        import verify_hostinger as verify
        from unittest.mock import patch
        self.verify = verify
        packages = {'mongo':'mongo-server', 'mongo-init':'mongo-server',
                    'scanner':'scanner', 'api':'hostinger-python', 'frontend':'hostinger-node'}
        digests = {'mongo-server':'1'*64, 'scanner':'2'*64,
                   'hostinger-python':'3'*64, 'hostinger-node':'4'*64}
        self.images = {service:'ghcr.io/mikecy-com/rteq-runtime-' + package + '@sha256:' + digests[package]
                       for service, package in packages.items()}
        self.profile = 'name: rteq\nservices:\n' + ''.join(
            f'  {service}:\n    image: {image}\n' for service, image in self.images.items())
        self.identities = {image:'sha256:' + str(index)*64
                           for index, image in enumerate(dict.fromkeys(self.images.values()), 5)}
        self.configured = dict(self.images)
        self.actual = {service:self.identities[image] for service, image in self.images.items()}
        self.calls = []
        self.files = {'/static/main.js':'a', '/static/main.css':'b'}
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/'profile.yml'
        self.path.write_text(self.profile)

        def inspect(service, template):
            self.calls.append(('inspect', service, template))
            if 'Health' in template:return 'healthy 0'
            if 'ExitCode' in template:return 'exited 0'
            if template == '{{.Config.Image}}':return self.configured[service]
            if template == '{{.Image}}':return self.actual[service]
            if 'Labels' in template:return SHA
            if 'Mounts' in template:return 'reviewed-source'
            self.fail(template)

        def docker(command, *args):
            self.calls.append((command, *args))
            if command == 'image':
                self.assertEqual(args[:3], ('inspect', '--format', '{{.Id}}'))
                return self.identities[args[3]]
            if command == 'logs':return 'RTEQ source ready ' + SHA
            self.assertEqual((command, *args[:3]), ('exec', 'rteq-frontend-1', 'node', '-e'))
            self.assertEqual(args[3], verify.ASSETS)
            return json.dumps({'revision':SHA, 'hashes':self.files})

        for name, value in (('PROFILE', self.path), ('inspect', inspect), ('docker', docker)):
            context = patch.object(verify, name, value)
            context.start()
            self.addCleanup(context.stop)

    def test_exact_pins_and_identities_pass_without_mutation(self):
        self.assertEqual(self.verify.reviewed_runtime_images(self.profile), self.images)
        self.assertEqual(self.verify.running_release(SHA), self.files)
        image_reads = [call for call in self.calls if call[0] == 'image']
        self.assertEqual(len(image_reads), 4)  # Mongo and its initializer share one pin.
        self.assertEqual({call[1] for call in self.calls if call[0] == 'inspect'
                          and call[2] == '{{.Image}}'}, set(self.images))
        self.assertTrue(all(call[0] in ('inspect','image','logs','exec') for call in self.calls))

    def test_each_wrong_runtime_reference_is_rejected(self):
        from unittest.mock import patch
        for service in self.images:
            with self.subTest(service=service), patch.dict(self.configured, {service:'unreviewed'}):
                with self.assertRaisesRegex(self.verify.VerificationError, service + ' image mismatch'):
                    self.verify.running_release(SHA)

    def test_moving_tags_fail_even_when_container_identity_matches(self):
        from unittest.mock import patch
        for service, image in self.images.items():
            with self.subTest(service=service), patch.dict(self.configured, {service:image.split('@')[0]+':latest'}):
                with self.assertRaises(self.verify.VerificationError):
                    self.verify.running_release(SHA)

    def test_each_wrong_running_image_identity_is_rejected(self):
        from unittest.mock import patch
        for service in self.images:
            with self.subTest(service=service), patch.dict(self.actual, {service:'sha256:'+'0'*64}):
                with self.assertRaisesRegex(self.verify.VerificationError, service + ' running image identity mismatch'):
                    self.verify.running_release(SHA)

    def test_missing_local_image_is_not_repaired_by_pulling(self):
        from unittest.mock import patch
        with patch.object(self.verify, 'docker', side_effect=self.verify.VerificationError('Docker check failed for image')) as command:
            with self.assertRaises(self.verify.VerificationError):
                self.verify.running_release(SHA)
        self.assertEqual(command.call_args.args,
                         ('image', 'inspect', '--format', '{{.Id}}', self.images['mongo']))
        self.assertEqual(command.call_count, 1)

    def test_invalid_local_image_identity_fails_closed(self):
        from unittest.mock import patch
        for identity in ('', '<no value>', 'sha256:abc', 'sha256:'+'A'*64, 'sha256:'+'0'*64+'\nextra'):
            with self.subTest(identity=identity), patch.dict(self.identities, {self.images['mongo']:identity}):
                with self.assertRaisesRegex(self.verify.VerificationError, 'local image identity unavailable'):
                    self.verify.running_release(SHA)

    def test_missing_duplicate_unpinned_and_wrong_package_profiles_are_rejected(self):
        for service, image in self.images.items():
            block = f'  {service}:\n    image: {image}\n'
            variants = {
                'missing_service':self.profile.replace(block, ''),
                'missing_image':self.profile.replace(block, f'  {service}:\n    user: nonroot\n'),
                'duplicate_service':self.profile + block,
                'duplicate_image':self.profile.replace(block, block + f'    image: {image}\n'),
                'moving_tag':self.profile.replace(block, block.replace(image, image.split('@')[0]+':latest')),
                'short_digest':self.profile.replace(block, block.replace(image, image[:-1])),
                'wrong_package':self.profile.replace(block, block.replace('ghcr.io/mikecy-com/', 'example.invalid/')),
                'alias':self.profile.replace(block, block.replace(image, '*runtime')),
                'interpolation':self.profile.replace(block, block.replace(image, '${RUNTIME_IMAGE}')),
            }
            for reason, text in variants.items():
                with self.subTest(service=service, reason=reason):
                    with self.assertRaises(self.verify.VerificationError):
                        self.verify.reviewed_runtime_images(text)
        self.assertEqual(self.calls, [])

    def test_mongodb_and_initializer_must_share_one_digest(self):
        old = '  mongo-init:\n    image: ' + self.images['mongo-init']
        different = old[:-64] + '9'*64
        with self.assertRaisesRegex(self.verify.VerificationError, 'MongoDB pins disagree'):
            self.verify.reviewed_runtime_images(self.profile.replace(old, different))

    def test_other_yaml_sections_or_nested_strings_cannot_supply_a_pin(self):
        block = '  api:\n    image: ' + self.images['api'] + '\n'
        without = self.profile.replace(block, '  api:\n    command: |\n      image: '+self.images['api']+'\n')
        for text in (without, without + 'volumes:\n' + block,
                     self.profile.replace(block, '') + 'x-example:\n' + block):
            with self.subTest(profile=text):
                with self.assertRaises(self.verify.VerificationError):
                    self.verify.reviewed_runtime_images(text)

    def test_unsupported_or_duplicate_services_section_fails_closed(self):
        for text in (self.profile.replace('services:', 'services: &shared'),
                     self.profile+'services:\n', self.profile.replace('  api:', '  api: &runtime'),
                     self.profile.replace('  api:', '  api: {}')):
            with self.subTest(profile=text):
                with self.assertRaises(self.verify.VerificationError):
                    self.verify.reviewed_runtime_images(text)

    def test_crlf_and_unrelated_services_remain_supported(self):
        text = self.profile + '  helper:\n    image: other.invalid/example:fixture\nvolumes:\n  api:\n'
        self.assertEqual(self.verify.reviewed_runtime_images(text.replace('\n', '\r\n')), self.images)

    def test_pin_validation_does_not_echo_profile_values(self):
        sensitive = 'DO-NOT-DISCLOSE-PROFILE-VALUE'
        text = self.profile.replace(self.images['api'], sensitive)
        with self.assertRaises(self.verify.VerificationError) as error:
            self.verify.reviewed_runtime_images(text)
        self.assertNotIn(sensitive, str(error.exception))

    def test_runtime_identity_change_is_detected_on_the_second_check(self):
        self.assertEqual(self.verify.running_release(SHA), self.files)
        self.actual['frontend'] = 'sha256:'+'0'*64
        with self.assertRaisesRegex(self.verify.VerificationError, 'frontend running image identity mismatch'):
            self.verify.running_release(SHA)

    def test_failed_image_inspection_does_not_echo_docker_diagnostics(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        # Exercise the original subprocess boundary rather than the setUp stand-in.
        import importlib.util
        spec = importlib.util.spec_from_file_location('verifier_boundary', Path(self.verify.__file__))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = SimpleNamespace(returncode=1, stdout='PRIVATE-STDOUT', stderr='PRIVATE-STDERR')
        with patch.object(module.subprocess, 'run', return_value=result) as process:
            with self.assertRaisesRegex(module.VerificationError, '^Docker check failed for image$'):
                module.docker('image', 'inspect', '--format', '{{.Id}}', self.images['mongo'])
        self.assertEqual(process.call_args.args[0][:3], ['docker','image','inspect'])
        self.assertEqual(process.call_args.kwargs, {'capture_output':True, 'text':True, 'timeout':20})
