from io import BytesIO

from PIL import Image, UnidentifiedImageError

MAX_BYTES = 8 * 1024 * 1024
_MAX_PIXELS = 16_000_000
_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
_DECODERS = list(_FORMATS)


def image_type(data: bytes) -> str:
    try:
        with Image.open(BytesIO(data), formats=_DECODERS) as image:
            mime = _FORMATS.get(image.format)
            if mime is None or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Choose a still PNG, JPEG or WebP image.")
            if image.width * image.height > _MAX_PIXELS:
                raise ValueError("Image dimensions are too large (maximum 16 megapixels).")
            image.verify()
        # Some decoders check the container in verify() and detect truncated pixels only on load().
        with Image.open(BytesIO(data), formats=_DECODERS) as image:
            image.load()
        return mime
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("The file could not be decoded as an image.") from exc
