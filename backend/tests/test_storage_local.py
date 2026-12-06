"""Storage readiness and image signatures for the current storage adapters."""
import pytest
from media_storage import storage_readiness, put_media_object, MediaStorageUnavailable


def test_storage_readiness_uses_actual_volume_and_cleans_up(tmp_path,monkeypatch):
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    monkeypatch.delenv('STORAGE_REQUIRE_MOUNT',raising=False)
    assert storage_readiness()=={'backend':'local','status':'ready'}
    assert not list(tmp_path.iterdir())


def test_missing_required_mount_blocks_readiness_and_writes(tmp_path,monkeypatch):
    monkeypatch.setenv('MEDIA_STORAGE_ROOT',str(tmp_path))
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    assert storage_readiness()=={'backend':'local','status':'unavailable'}
    with pytest.raises(MediaStorageUnavailable):
        put_media_object('cms','no-volume',b'image')
    assert not list(tmp_path.iterdir())

def test_webp_signature_for_private_uploads():
    from storage import image_file_signature_matches, validated_content_type
    valid=b'RIFF'+(12).to_bytes(4,'little')+b'WEBPVP8 '+b'content'
    assert image_file_signature_matches('.webp',valid)
    assert validated_content_type('.webp',valid)=='image/webp'
    assert not image_file_signature_matches('.webp',b'RIFF1234WAVE')
    assert not image_file_signature_matches('.webp',b'<html>broken upload</html>')
    assert image_file_signature_matches('.png',b'\x89PNG\r\n\x1a\n')

