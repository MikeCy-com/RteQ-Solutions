"""Private profile avatars: reuse the mounted private volume and legacy read adapter."""
import hashlib
import os

from private_file_storage import PREFIX, PrivateFileStorageUnavailable, save_private_file, read_private_file


def store_avatar(user_id, version, clean):
    # A configured VPS never falls back to remote storage if its mount is unavailable.
    if os.environ.get('PRIVATE_FILE_STORAGE_ROOT') or os.environ.get('STORAGE_REQUIRE_MOUNT') == '1':
        return save_private_file(clean, '.webp')
    # Preserve compatibility with non-VPS deployments that have legacy storage only.
    from storage import put_object
    return put_object(f"{os.environ['STORAGE_APP_NAME']}/profiles/{user_id}/{version}.webp",
                      clean, 'image/webp')['path']


def load_avatar(key, expected_sha256):
    if not isinstance(key, str) or not key or not expected_sha256:
        raise PrivateFileStorageUnavailable('Invalid profile image reference.')
    if key.startswith(PREFIX):
        if not key.endswith('.webp'):
            raise PrivateFileStorageUnavailable('Invalid private profile image key.')
        data = read_private_file(key)
    else:
        from storage import get_object
        data = get_object(key)
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise AvatarIntegrityError('Profile image integrity verification failed.')
    return data


class AvatarIntegrityError(ValueError):
    pass
