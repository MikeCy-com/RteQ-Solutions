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
