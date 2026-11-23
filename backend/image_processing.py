"""Single image validation/normalization path for CMS, Shop, profile images.

No remote calls or storage writes here. Reject mismatched/unsupported images
and strip source metadata by re-encoding before any image is published.
"""
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError


class ImageUploadError(ValueError):
    """An uploaded file cannot be accepted as a publishable image."""


def normalize_image(data:bytes, *, max_bytes:int=10*1024*1024,
                    max_pixels:int=30_000_000, max_dimension:int=2400,
                    quality:int=88)->tuple[bytes,int,int]:
    if not data or len(data)>max_bytes:
        raise ImageUploadError('Image is empty or exceeds the upload limit.')
    try:
        with Image.open(BytesIO(data)) as source:
            if source.format not in ('JPEG','PNG','WEBP'):
                raise ImageUploadError('Only JPEG, PNG and WebP images are supported.')
            if not source.width or not source.height or source.width*source.height>max_pixels:
                raise ImageUploadError('Image dimensions exceed the upload limit.')
            # Reject corrupt/truncated inputs and strip EXIF, GPS and other metadata.
            source.load()
            processed=ImageOps.exif_transpose(source)
            processed.thumbnail((max_dimension,max_dimension),Image.Resampling.LANCZOS)
            # Keep PNG/WebP transparency by writing RGBA when necessary; otherwise RGB.
            if processed.mode in ('RGBA','LA') or 'transparency' in processed.info:
                processed=processed.convert('RGBA')
            else:
                processed=processed.convert('RGB')
            result=BytesIO()
            processed.save(result,format='WEBP',quality=quality,method=4)
            return result.getvalue(),processed.width,processed.height
    except (ImageUploadError,UnidentifiedImageError,OSError,ValueError,
            Image.DecompressionBombError) as exc:
        raise ImageUploadError('Upload a valid JPEG, PNG or WebP image within the size and dimension limits.') from exc
