"""Sanitized CMS and Shop images use one strict, metadata-free WebP contract."""
import io

import pytest
from PIL import Image

import media_image as transform


def png_bytes(mode='RGBA',size=(12,8),color=(255,0,0,80)):
    im=Image.new(mode,size,color)
    buf=io.BytesIO()
    im.save(buf,format='PNG')
    return buf.getvalue()


def test_png_transparency_is_preserved_and_exif_free():
    clean,width,height=transform.sanitize_public_image(png_bytes())
    assert (width,height)==(12,8)
    with Image.open(io.BytesIO(clean)) as im:
        assert im.format=='WEBP'
        assert im.mode=='RGBA'
        assert im.getpixel((0,0))[3] < 180
        assert not im.getexif()


def test_orientation_applied_before_resizing():
    image=Image.new('RGB',(9,5),'white')
    exif=Image.Exif()
    exif[274]=6
    source=io.BytesIO()
    image.save(source,format='JPEG',exif=exif)
    clean,width,height=transform.sanitize_public_image(source.getvalue())
    assert (width,height)==(5,9)
    with Image.open(io.BytesIO(clean)) as result:
        assert result.format=='WEBP'
        assert not result.getexif().get(274)


def test_static_jpeg_and_webp_accepted():
    for file_type in ('JPEG','WEBP'):
        im=Image.new('RGB',(10,10),'white')
        out=io.BytesIO();im.save(out,format=file_type)
        clean,w,h=transform.sanitize_public_image(out.getvalue())
        assert (w,h)==(10,10)
        assert Image.open(io.BytesIO(clean)).format=='WEBP'


def test_gif_bmp_malformed_and_empty_images_rejected():
    for file_type in ('GIF','BMP'):
        im=Image.new('RGB',(10,10),'white')
        out=io.BytesIO();im.save(out,format=file_type)
        with pytest.raises(transform.InvalidMediaImage):
            transform.sanitize_public_image(out.getvalue())
    for data in (b'',b'not an image'):
        with pytest.raises(transform.InvalidMediaImage):
            transform.sanitize_public_image(data)


def test_pixel_and_byte_caps_are_enforced_before_conversion(monkeypatch):
    monkeypatch.setattr(transform,'MAX_IMAGE_PIXELS',20)
    with pytest.raises(transform.InvalidMediaImage):
        transform.sanitize_public_image(png_bytes())
    monkeypatch.setattr(transform,'MAX_IMAGE_PIXELS',30_000_000)
    monkeypatch.setattr(transform,'MAX_UPLOAD_BYTES',10)
    with pytest.raises(transform.InvalidMediaImage):
        transform.sanitize_public_image(png_bytes())


def test_avatar_uses_same_static_format_rules_and_smaller_dimensions():
    source = io.BytesIO()
    Image.new('RGB',(1000,500),'white').save(source,format='JPEG')
    clean,w,h=transform.sanitize_avatar(source.getvalue())
    assert (w,h)==(600,300)
    assert Image.open(io.BytesIO(clean)).format=='WEBP'
    for fmt in ('GIF','BMP'):
        source=io.BytesIO()
        Image.new('RGB',(12,12),'white').save(source,format=fmt)
        with pytest.raises(transform.InvalidMediaImage):
            transform.sanitize_avatar(source.getvalue())


def test_animated_webp_and_oversized_avatars_are_rejected():
    source=io.BytesIO()
    frames=[Image.new('RGB',(12,12),color) for color in ('red','blue')]
    frames[0].save(source,format='WEBP',save_all=True,append_images=frames[1:],duration=100,loop=0)
    with pytest.raises(transform.InvalidMediaImage):
        transform.sanitize_avatar(source.getvalue())
    with pytest.raises(transform.InvalidMediaImage):
        transform.sanitize_avatar(b'x'*(5*1024*1024+1))


def test_avatar_persists_privately_without_remote_credentials(tmp_path,monkeypatch):
    import hashlib
    from avatar_media import store_avatar,load_avatar,AvatarIntegrityError
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    monkeypatch.delenv('STORAGE_APP_NAME',raising=False)
    monkeypatch.delenv('EMERGENT_LLM_KEY',raising=False)
    monkeypatch.delenv('STORAGE_REQUIRE_MOUNT',raising=False)
    clean,_,_=transform.sanitize_avatar(png_bytes())
    key=store_avatar('user-1','version-1',clean)
    assert key.startswith('private-local-v1/') and key.endswith('.webp')
    assert load_avatar(key,hashlib.sha256(clean).hexdigest())==clean
    assert (tmp_path/key.split('/')[-1]).stat().st_mode&0o777==0o600
    with pytest.raises(AvatarIntegrityError):
        load_avatar(key,'0'*64)


def test_avatar_missing_required_mount_never_uses_legacy_fallback(tmp_path,monkeypatch):
    from avatar_media import store_avatar
    from private_file_storage import PrivateFileStorageUnavailable
    monkeypatch.setenv('PRIVATE_FILE_STORAGE_ROOT',str(tmp_path))
    monkeypatch.setenv('STORAGE_REQUIRE_MOUNT','1')
    clean,_,_=transform.sanitize_avatar(png_bytes())
    with pytest.raises(PrivateFileStorageUnavailable):
        store_avatar('user-1','version-1',clean)
    assert not list(tmp_path.iterdir())


def test_existing_avatar_remains_readable_and_integrity_checked(monkeypatch):
    import hashlib
    import sys
    from types import SimpleNamespace
    from avatar_media import load_avatar,AvatarIntegrityError
    data=b'legacy sanitized image'
    monkeypatch.setitem(sys.modules,'storage',SimpleNamespace(get_object=lambda key:data))
    assert load_avatar('legacy/profiles/user/photo.webp',hashlib.sha256(data).hexdigest())==data
    with pytest.raises(AvatarIntegrityError):
        load_avatar('legacy/profiles/user/photo.webp','0'*64)
