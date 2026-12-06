"""Durable, local public-image storage for CMS and Shop on self-hosted VPS.

Only public, sanitized WebP assets use this storage. Private documents,
file-orders, and previous external object-store paths remain in their
existing storage system. The root must be a mounted persistent volume.
"""
import hashlib
import logging
import os
import re
import tempfile
from pathlib import Path
from persistent_mount import is_persistent_mount

logger=logging.getLogger(__name__)
_LOCAL_KEY=re.compile(r'^media-local-v1/(cms|shop)/([A-Za-z0-9_-]{1,100})\.webp$')


class MediaStorageUnavailable(RuntimeError):
    pass


def _root():
    configured=(os.environ.get('MEDIA_STORAGE_ROOT') or '').strip()
    if not configured or not os.path.isabs(configured):
        raise MediaStorageUnavailable('MEDIA_STORAGE_ROOT must be an absolute path to a persistent volume')
    base=Path(configured)
    if not base.is_dir():
        raise MediaStorageUnavailable('MEDIA_STORAGE_ROOT directory does not exist')
    if os.environ.get('STORAGE_REQUIRE_MOUNT')=='1' and not is_persistent_mount(base):
        raise MediaStorageUnavailable('Public media volume is not mounted')
    return base


def _local_path(key):
    match=_LOCAL_KEY.fullmatch(key or '')
    if not match:
        raise ValueError('Invalid local media key')
    base=_root()
    return base / match.group(1) / (match.group(2)+'.webp')


def media_key(purpose,media_id):
    key=f'media-local-v1/{purpose}/{media_id}.webp'
    if not _LOCAL_KEY.fullmatch(key):
        raise ValueError('Invalid media identifier or purpose')
    return key


def put_media_object(purpose,media_id,data):
    """Atomically persist a sanitized image; no silent ephemeral fallback."""
    key=media_key(purpose,media_id)
    path=_local_path(key)
    tempfile_name=None
    try:
        path.parent.mkdir(mode=0o750,exist_ok=True)
        # Write to a same-filesystem temporary file, then atomically link the
        # completed inode without ever overwriting an existing media ID.
        with tempfile.NamedTemporaryFile(prefix='.upload-',suffix='.tmp',dir=path.parent,delete=False) as temp:
            tempfile_name=temp.name
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            os.fchmod(temp.fileno(),0o640)
        os.link(tempfile_name,path)
        os.unlink(tempfile_name)
        tempfile_name=None
        directory_fd=os.open(path.parent,os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError as exc:
        logger.error('media_storage_write_failed purpose=%s error_type=%s',purpose,type(exc).__name__)
        raise MediaStorageUnavailable('Public media storage is unavailable') from exc
    finally:
        if tempfile_name:
            try:os.unlink(tempfile_name)
            except FileNotFoundError:pass
    return {'path':key,'sha256':hashlib.sha256(data).hexdigest()}


def get_media_object(key):
    """Read both new mounted-volume keys and existing external storage keys."""
    if (key or '').startswith('media-local-v1/'):
        path=_local_path(key)
        try:
            return path.read_bytes()
        except OSError as exc:
            logger.error('media_storage_read_failed error_type=%s',type(exc).__name__)
            raise MediaStorageUnavailable('Public media storage is unavailable') from exc
    # Legacy public media stored before VPS migration are still supported.
    from storage import get_object
    return get_object(key)


def storage_readiness():
    """Verify local persistent public-media I/O without touching customer assets."""
    try:
        root=_root()
        with tempfile.NamedTemporaryFile(dir=root,prefix='.rteq-storage-check-',delete=True) as probe:
            probe.write(b'rteq-storage-ready')
            probe.flush()
            os.fsync(probe.fileno())
            probe.seek(0)
            if probe.read()!=b'rteq-storage-ready':
                raise MediaStorageUnavailable('Media probe mismatch')
        return {'backend':'local','status':'ready'}
    except (OSError,MediaStorageUnavailable):
        return {'backend':'local','status':'unavailable'}
