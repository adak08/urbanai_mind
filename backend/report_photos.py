from hashlib import sha256
from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageOps


MAX_PHOTO_BYTES = 4 * 1024 * 1024
MAX_REQUEST_BYTES = MAX_PHOTO_BYTES + 32 * 1024
MAX_NORMALIZED_PHOTO_BYTES = 2 * 1024 * 1024
MEDIA_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}


def normalize_photo(content: bytes, content_type: str | None) -> tuple[bytes, str]:
    if len(content) > MAX_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Photo must be 4 MiB or smaller.")
    expected_format = MEDIA_FORMATS.get(content_type)
    if not expected_format:
        raise HTTPException(status_code=415, detail="Upload a JPEG or PNG photo.")

    try:
        with Image.open(BytesIO(content), formats=[expected_format]) as candidate:
            if candidate.width * candidate.height > 24_000_000:
                raise HTTPException(status_code=413, detail="Photo must have at most 24 megapixels.")
            if getattr(candidate, "n_frames", 1) != 1:
                raise HTTPException(status_code=422, detail="Upload a single still photo.")
            candidate.verify()
        with Image.open(BytesIO(content), formats=[expected_format]) as original:
            image = ImageOps.exif_transpose(original)
            image.thumbnail((1600, 1600))
            rgba = image.convert("RGBA")
            clean = Image.new("RGB", rgba.size, "white")
            clean.paste(rgba, mask=rgba.getchannel("A"))
            buffer = BytesIO()
            clean.save(buffer, format="JPEG", quality=82)
            normalized = buffer.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(status_code=422, detail="Photo is unreadable or its contents do not match the file type.") from None

    if len(normalized) > MAX_NORMALIZED_PHOTO_BYTES:
        raise HTTPException(status_code=413, detail="Normalized photo is too large.")
    return normalized, sha256(normalized).hexdigest()
