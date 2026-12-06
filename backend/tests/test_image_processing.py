"""Regression coverage for every publishable image entry point."""
from io import BytesIO
import pytest
from PIL import Image
from image_processing import normalize_image, ImageUploadError

def sample(fmt='PNG', mode='RGB', size=(120,64)):
    image=Image.new(mode,size,(220,10,80,128) if mode=='RGBA' else (220,10,80))
    stream=BytesIO()
    image.save(stream,format=fmt)
    return stream.getvalue()

@pytest.mark.parametrize('format_name',['JPEG','PNG','WEBP'])
def test_image_upload_accepts_supported_formats_and_encodes_webp(format_name):
    content,width,height=normalize_image(sample(format_name))
    with Image.open(BytesIO(content)) as image:
        assert image.format=='WEBP'
        assert image.size==(width,height)==(120,64)

def test_png_transparency_is_preserved():
    content,_,_=normalize_image(sample('PNG','RGBA'))
    with Image.open(BytesIO(content)) as image:
        assert image.mode=='RGBA'
        assert image.getpixel((10,10))[3]<255

def test_image_uploads_are_resized_and_profile_limits_apply():
    content,width,height=normalize_image(sample('JPEG',size=(1000,500)),max_dimension=600)
    assert (width,height)==(600,300)
    assert content

@pytest.mark.parametrize('payload',[b'',b'not-an-image',b'%PDF-123',b'GIF89a'])
def test_invalid_images_fail_validation(payload):
    with pytest.raises(ImageUploadError):
        normalize_image(payload)

def test_large_upload_and_excessive_dimensions_are_rejected():
    with pytest.raises(ImageUploadError):
        normalize_image(sample(),max_bytes=3)
    with pytest.raises(ImageUploadError):
        normalize_image(sample(),max_pixels=100)

def test_metadata_not_copied_into_normalized_image():
    im=Image.new('RGB',(20,20),(50,60,70))
    exif=Image.Exif();exif[270]='private test annotation'
    buffer=BytesIO();im.save(buffer,format='JPEG',exif=exif)
    content,_,_=normalize_image(buffer.getvalue())
    with Image.open(BytesIO(content)) as output:
        assert not output.getexif()
