from base64 import b64encode
from io import BytesIO

import pytest
from PIL import Image

from app.core.auth_security import AuthError
from app.services.donation_photos import sanitise_photo


def jpeg_payload() -> str:
    file = BytesIO()
    image = Image.new("RGB", (64, 48), "green")
    exif = image.getexif()
    exif[270] = "Private test metadata"
    image.save(file, format="JPEG", exif=exif)
    return b64encode(file.getvalue()).decode("ascii")


def test_photo_reencoding_preserves_size_and_strips_metadata():
    clean = sanitise_photo(jpeg_payload())
    assert clean is not None
    with Image.open(BytesIO(clean)) as photo:
        assert photo.size == (64, 48)
        assert not photo.getexif()
    assert b"Private test metadata" not in clean


@pytest.mark.parametrize("payload", ["bad!", "dGVzdA==", "A" * 524_292])
def test_invalid_photo_is_rejected(payload):
    with pytest.raises(AuthError) as error:
        sanitise_photo(payload)
    assert (error.value.status, error.value.code) == (422, "INVALID_DONATION_PHOTO")
