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
    def run_check(self, ref=SHA, failure=''):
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
            result=subprocess.run(['bash',str(SCRIPT),ref],env=env,capture_output=True,text=True,timeout=10)
            commands=calls.read_text()
            self.assertNotRegex(commands,r'\b(up|down|restart|stop|prune)\b')
            return result,commands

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
