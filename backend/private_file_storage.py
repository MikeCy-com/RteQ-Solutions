"""Durable private original/modified tuning file storage.

Dedicated non-public named volume. No file is served without the existing
order-scoped download API, scanner status and integrity check.
Legacy object-store keys remain readable through the existing adapter.
"""
import os
import re
import secrets
import stat
from pathlib import Path
from persistent_mount import is_persistent_mount

PREFIX='private-local-v1/'
EXTENSIONS=frozenset({'.bin','.ori','.mod','.txt','.csv','.log','.pdf','.png','.jpg','.jpeg','.webp'})
OBJECT_NAME=re.compile(r'^[0-9a-f]{48}\.(?:bin|ori|mod|txt|csv|log|pdf|png|jpg|jpeg|webp)$')
MAX_STORED_BYTES=20*1024*1024


class PrivateFileStorageUnavailable(RuntimeError):
    pass


def storage_root():
    configured=(os.environ.get('PRIVATE_FILE_STORAGE_ROOT') or '').strip()
    if not configured:
        raise PrivateFileStorageUnavailable('Private file storage volume is not configured.')
    root=Path(configured)
    if root.is_symlink() or not root.is_absolute() or not root.is_dir():
        raise PrivateFileStorageUnavailable('Private file storage volume is unavailable.')
    if os.environ.get('STORAGE_REQUIRE_MOUNT')=='1' and not is_persistent_mount(root):
        raise PrivateFileStorageUnavailable('Private file storage volume is not mounted.')
    return root


def save_private_file(data,extension):
    if extension not in EXTENSIONS or not isinstance(data,bytes) or not 0<len(data)<=MAX_STORED_BYTES:
        raise PrivateFileStorageUnavailable('Invalid private file payload.')
    root=storage_root()
    for _ in range(3):
        name=secrets.token_hex(24)+extension
        filename=root/name
        flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL
        if hasattr(os,'O_NOFOLLOW'):flags|=os.O_NOFOLLOW
        try:
            descriptor=os.open(filename,flags,0o600)
        except FileExistsError:
            continue
        except OSError as exc:
            raise PrivateFileStorageUnavailable('Private file write unavailable.') from exc
        try:
            with os.fdopen(descriptor,'wb') as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            return PREFIX+name
        except Exception as exc:
            try:filename.unlink(missing_ok=True)
            except OSError:pass
            raise PrivateFileStorageUnavailable('Private file write failed.') from exc
    raise PrivateFileStorageUnavailable('Could not allocate a unique private file key.')


def read_private_file(object_key):
    if not isinstance(object_key,str) or not object_key.startswith(PREFIX):
        raise PrivateFileStorageUnavailable('Not a local private file key.')
    name=object_key[len(PREFIX):]
    if not OBJECT_NAME.fullmatch(name):
        raise PrivateFileStorageUnavailable('Invalid private file key.')
    root=storage_root()
    flags=os.O_RDONLY
    if hasattr(os,'O_NOFOLLOW'):flags|=os.O_NOFOLLOW
    try:
        descriptor=os.open(root/name,flags)
        with os.fdopen(descriptor,'rb') as source:
            info=os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size>MAX_STORED_BYTES:
                raise PrivateFileStorageUnavailable('Invalid private file contents.')
            return source.read(MAX_STORED_BYTES+1)
    except (OSError,ValueError) as exc:
        raise PrivateFileStorageUnavailable('Private file read unavailable.') from exc
