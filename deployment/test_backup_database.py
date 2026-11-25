"""Mocked tests for backup upload policy; never access a database or S3."""
import json
import unittest
from datetime import datetime,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import backup_database as b

ENV={'BACKUP_MONGO_IMAGE':'mongo@sha256:'+'a'*64,
     'BACKUP_AGE_RECIPIENT':'age1'+'q'*58,'BACKUP_BUCKET':'backup-example',
     'BACKUP_BUCKET_OWNER':'123456789012','BACKUP_AWS_REGION':'eu-central-1'}
NOW=datetime(2026,11,25,12,tzinfo=timezone.utc)

class BackupTests(unittest.TestCase):
    def test_config_requires_immutable_image_and_public_recipient(self):
        self.assertEqual(b.configuration(ENV)['bucket'],'backup-example')
        for key,value in [('BACKUP_MONGO_IMAGE','mongo:7.0'),('BACKUP_AGE_RECIPIENT','AGE-SECRET-KEY-example'),
                          ('BACKUP_BUCKET_OWNER','bad'),('BACKUP_BUCKET','https://example.org')]:
            with self.assertRaises(b.BackupFailure):
                b.configuration({**ENV,key:value})

    def test_upload_requires_lock_checksum_and_version(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'backup.age'
            path.write_bytes(b'ciphertext fixture')
            expected=b.archive_checksum(path)
            with patch.object(b.subprocess,'run',return_value=SimpleNamespace(
                returncode=0,stdout=json.dumps({'ChecksumSHA256':expected,'VersionId':'v1'}).encode())) as run:
                b.upload(b.configuration(ENV),path,NOW)
            args=run.call_args.args[0]
            for flag,value in [('--if-none-match','*'),('--object-lock-mode','COMPLIANCE'),
                               ('--object-lock-retain-until-date','2026-12-30T12:00:00Z'),
                               ('--checksum-sha256',expected),('--expected-bucket-owner','123456789012')]:
                self.assertEqual(args[args.index(flag)+1],value)
            self.assertNotIn('--no-verify-ssl',args)
            self.assertEqual(run.call_args.kwargs['env']['AWS_IGNORE_CONFIGURED_ENDPOINT_URLS'],'true')

    def test_upload_errors_never_count_as_success(self):
        with TemporaryDirectory() as d:
            path=Path(d)/'backup.age'
            path.write_bytes(b'ciphertext fixture')
            expected=b.archive_checksum(path)
            for code,body in [(1,{}),(0,{}),(0,{'ChecksumSHA256':expected,'VersionId':'null'}),
                              (0,{'ChecksumSHA256':'wrong','VersionId':'v1'})]:
                with patch.object(b.subprocess,'run',return_value=SimpleNamespace(
                    returncode=code,stdout=json.dumps(body).encode())):
                    with self.assertRaises(b.BackupFailure):
                        b.upload(b.configuration(ENV),path,NOW)

    def test_status_contains_no_archive_or_credentials(self):
        with TemporaryDirectory() as d:
            path=Path(d)
            b.publish_status(path,'failed',NOW.isoformat(),error='offsite_upload_failed')
            data=json.loads((path/'status.json').read_text())
            self.assertEqual(set(data),{'state','started_at','updated_at','last_success_at','error_code'})
            self.assertEqual(data['error_code'],'offsite_upload_failed')
            self.assertEqual((path/'status.json').stat().st_mode & 0o777,0o644)

if __name__=='__main__':
    unittest.main()
