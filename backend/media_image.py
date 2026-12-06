"""One safe, consistent conversion path for staff-uploaded public images.

CMS, Shop and profile avatars accept static JPEG/PNG/WebP only. Normalize orientation,
strip user-supplied metadata, retain alpha transparency, and output WebP.
"""
import io
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_UPLOAD_BYTES = 10*1024*1024
MAX_IMAGE_PIXELS = 30_000_000
MAX_IMAGE_EDGE = 2400
ACCEPTED_FORMATS = frozenset({'JPEG','PNG','WEBP'})


class InvalidMediaImage(ValueError):
    pass


def sanitize_public_image(raw):
    return _sanitize_image(raw, max_bytes=MAX_UPLOAD_BYTES, max_pixels=MAX_IMAGE_PIXELS, max_edge=MAX_IMAGE_EDGE, quality=88)


def sanitize_avatar(raw):
    return _sanitize_image(raw, max_bytes=5*1024*1024, max_pixels=12_000_000, max_edge=600, quality=86)


def _sanitize_image(raw, *, max_bytes, max_pixels, max_edge, quality):
    if not raw or len(raw)>max_bytes:
        raise InvalidMediaImage('Image exceeds the upload size limit.')
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in ACCEPTED_FORMATS:
                raise InvalidMediaImage('Only JPEG, PNG and WebP images are supported.')
            if source.width<=0 or source.height<=0 or source.width*source.height>max_pixels:
                raise InvalidMediaImage('Image dimensions are too large.')
            # An animation must not be silently stored as only its first frame.
            if getattr(source,'is_animated',False) and getattr(source,'n_frames',1)>1:
                raise InvalidMediaImage('Upload a static image rather than an animation.')
            # Exif rotation is applied to the pixels and all metadata is discarded.
            oriented=ImageOps.exif_transpose(source)
            oriented.thumbnail((max_edge,max_edge), Image.Resampling.LANCZOS)
            has_alpha='A' in oriented.getbands() or 'transparency' in oriented.info
            cleaned=oriented.convert('RGBA' if has_alpha else 'RGB')
            width,height=cleaned.size
            out=io.BytesIO()
            cleaned.save(out,format='WEBP',quality=quality)
            return out.getvalue(),width,height
    except InvalidMediaImage:
        raise
    except (ValueError,OSError,UnidentifiedImageError,Image.DecompressionBombError) as exc:
        raise InvalidMediaImage('Image content is not a supported or valid static image.') from exc
