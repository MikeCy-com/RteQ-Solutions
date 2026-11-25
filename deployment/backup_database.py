"""Host-side encrypted MongoDB backup. Never writes a plaintext archive."""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import stat
import subprocess
import tempfile
from datetime import datetime, timezone, timedelta
from uuid import uuid4

WORK=Path('/var/lib/rteq-backup/private')
STATUS=Path('/var/lib/rteq-backup/status')
MAX_BYTES=4*1024**3  # Single PUT; larger installations need reviewed multipart backup.
DUMP_TIMEOUT=5400
UPLOAD_TIMEOUT=3600
RETENTION_DAYS=35


class BackupFailure(RuntimeError):
    pass


def utcnow():
    return datetime.now(timezone.utc)


def configuration(env):
    def field(name, pattern):
        value=env.get(name,'')
        if not re.fullmatch(pattern,value):
            raise BackupFailure('invalid_configuration')
        return value
    return {
        'image':field('BACKUP_MONGO_IMAGE',r'mongo@sha256:[0-9a-f]{64}'),
        'recipient':field('BACKUP_AGE_RECIPIENT',r'age1[0-9a-z]{58}'),
        'bucket':field('BACKUP_BUCKET',r'[a-z0-9][a-z0-9-]{1,61}[a-z0-9]'),
        'owner':field('BACKUP_BUCKET_OWNER',r'[0-9]{12}'),
        'region':field('BACKUP_AWS_REGION',r'[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+'),
        'config':Path('/etc/rteq-backup/mongodump.yml'),
    }


def secure_config(path):
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode & 0o077:
        raise BackupFailure('unsafe_mongo_config')


def read_status(path):
    try:
        with path.open('rb') as stream:
            value=json.loads(stream.read(4097))
        return value if isinstance(value,dict) else {}
    except (OSError,ValueError):
        return {}


def publish_status(directory,state,started,last_success=None,error=None):
    row={'state':state,'started_at':started,'updated_at':utcnow().isoformat(),
         'last_success_at':last_success,'error_code':error}
    fd,filename=tempfile.mkstemp(prefix='.status-',dir=directory)
    try:
        with os.fdopen(fd,'w') as stream:
            json.dump(row,stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.fchmod(stream.fileno(),0o644)
        os.replace(filename,directory/'status.json')
    finally:
        if os.path.exists(filename):os.unlink(filename)


def _limit_ciphertext():
    # The writer is age, not mongodump. Never allocate unlimited local disk.
    resource.setrlimit(resource.RLIMIT_FSIZE,(MAX_BYTES,MAX_BYTES))


def encrypted_dump(cfg,destination):
    name='rteq-backup-'+uuid4().hex
    dump=None
    encrypt=None
    command=['docker','run','--rm','--pull','never','--name',name,
             '--network','rteq_database','--log-driver','none','--read-only','--cap-drop','ALL',
             '--user','0:0','--entrypoint','mongodump',
             '--security-opt','no-new-privileges:true','--pids-limit','64',
             '--memory','512m','--cpus','1.0','--tmpfs','/tmp:rw,noexec,nosuid,size=32m',
             '--mount',f"type=bind,src={cfg['config']},dst=/run/backup.yml,readonly",
             cfg['image'],'--config=/run/backup.yml','--archive','--gzip','--oplog']
    try:
        with destination.open('xb') as out:
            dump=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            try:
                encrypt=subprocess.Popen(['age','--encrypt','--recipient',cfg['recipient']],
                    stdin=dump.stdout,stdout=out,stderr=subprocess.DEVNULL,preexec_fn=_limit_ciphertext)
            finally:
                dump.stdout.close()
            if encrypt.wait(timeout=DUMP_TIMEOUT)!=0:
                raise BackupFailure('encryption_failed')
            if dump.wait(timeout=30)!=0:
                raise BackupFailure('database_dump_failed')
            out.flush()
            os.fsync(out.fileno())
        size=destination.stat().st_size
        if not 0<size<MAX_BYTES:
            raise BackupFailure('archive_size_invalid')
    except subprocess.TimeoutExpired:
        raise BackupFailure('dump_timeout') from None
    finally:
        for proc in (encrypt,dump):
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
        # Killing docker CLI alone may leave the container running.
        # Only this invocation's random container name is ever removed.
        try:
            subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL,timeout=30,check=False)
        except (OSError,subprocess.TimeoutExpired):
            pass


def archive_checksum(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            digest.update(chunk)
    return base64.b64encode(digest.digest()).decode('ascii')


def upload(cfg,path,moment):
    checksum=archive_checksum(path)
    key=f"rteq/mongo/{moment:%Y/%m/%d}/{moment:%Y%m%dT%H%M%SZ}-{uuid4().hex}.archive.gz.age"
    until=(moment+timedelta(days=RETENTION_DAYS)).strftime('%Y-%m-%dT%H:%M:%SZ')
    command=['aws','s3api','put-object','--bucket',cfg['bucket'],'--key',key,
             '--body',str(path),'--region',cfg['region'],'--expected-bucket-owner',cfg['owner'],
             '--checksum-algorithm','SHA256','--checksum-sha256',checksum,
             '--if-none-match','*','--object-lock-mode','COMPLIANCE',
             '--object-lock-retain-until-date',until,'--output','json','--no-cli-pager']
    env={**os.environ,'AWS_IGNORE_CONFIGURED_ENDPOINT_URLS':'true','AWS_MAX_ATTEMPTS':'2'}
    try:
        result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              timeout=UPLOAD_TIMEOUT,env=env,check=False)
        if result.returncode!=0:
            raise BackupFailure('offsite_upload_failed')
        response=json.loads(result.stdout)
        if response.get('ChecksumSHA256')!=checksum or not response.get('VersionId') or response['VersionId']=='null':
            raise BackupFailure('offsite_confirmation_invalid')
    except subprocess.TimeoutExpired:
        raise BackupFailure('offsite_timeout') from None
    except (ValueError,AttributeError):
        raise BackupFailure('offsite_confirmation_invalid') from None


def run():
    os.umask(0o077)
    WORK.mkdir(mode=0o700,parents=True,exist_ok=True)
    STATUS.mkdir(mode=0o755,parents=True,exist_ok=True)
    # Status contains timestamps and fixed error codes only, not backup data.
    STATUS.chmod(0o755)
    with (WORK/'backup.lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            print('Backup already running.')
            return 1
        started=utcnow().isoformat()
        last=read_status(STATUS/'status.json').get('last_success_at')
        publish_status(STATUS,'running',started,last)
        try:
            cfg=configuration(os.environ)
            secure_config(cfg['config'])
            with tempfile.TemporaryDirectory(prefix='ciphertext-',dir=WORK) as directory:
                path=Path(directory)/'backup.age'
                encrypted_dump(cfg,path)
                upload(cfg,path,utcnow())
            publish_status(STATUS,'success',started,utcnow().isoformat())
            print('Encrypted database backup uploaded with checksum and retention request confirmed.')
            return 0
        except Exception as exc:
            code=str(exc) if isinstance(exc,BackupFailure) else 'backup_runtime_error'
            publish_status(STATUS,'failed',started,last,code)
            print('Backup failed: '+code)
            return 1


if __name__=='__main__':
    raise SystemExit(run())
