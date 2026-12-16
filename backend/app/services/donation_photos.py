from base64 import b64decode, b64encode
from binascii import Error
from io import BytesIO

from PIL import Image

from app.core.auth_security import AuthError

MAX_PHOTO_BYTES = 384 * 1024
MAX_PHOTO_BASE64 = MAX_PHOTO_BYTES * 4 // 3
MAX_PHOTO_EDGE = 1280


def sanitise_photo(encoded: str | None) -> bytes | None:
    if encoded is None:
        return None
    try:
        data = b64decode(encoded, validate=True)
        if len(data) > MAX_PHOTO_BYTES:
            raise ValueError
        with Image.open(BytesIO(data), formats=("JPEG",)) as photo:
            if max(photo.size) > MAX_PHOTO_EDGE:
                raise ValueError
            image = photo.convert("RGB")
            image.info.clear()
            output = BytesIO()
            # Re-encoding keeps the pixels and strips metadata and appended data.
            for quality in (82, 65, 50):
                output.seek(0)
                output.truncate()
                image.save(output, format="JPEG", quality=quality)
                if output.tell() <= MAX_PHOTO_BYTES:
                    return output.getvalue()
    except Error, OSError, ValueError, Image.DecompressionBombError:
        pass
    raise AuthError(
        422, "INVALID_DONATION_PHOTO", "Choose another photo within the size limit."
    )


def encode_photo(photo: bytes | None) -> str | None:
    return b64encode(photo).decode("ascii") if photo is not None else None
