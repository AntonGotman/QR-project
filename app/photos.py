"""Image limits and encoding shared by profiles and catalogue cards."""

from io import BytesIO

from django.core.exceptions import ValidationError
from PIL import Image, ImageOps

MAX_BYTES = 4 * 1024 * 1024
MAX_PIXELS = 16_000_000
LIMIT_MESSAGE = "Выберите фото до 4 МБ и 16 Мп."


def check_size(upload, image=None):
    if upload.size > MAX_BYTES or (image is not None and image.width * image.height > MAX_PIXELS):
        raise ValidationError(LIMIT_MESSAGE)


def webp(image, edge, quality=83):
    resized = image.copy()
    resized.thumbnail((edge, edge))
    output = BytesIO()
    resized.convert("RGB").save(output, format="WEBP", quality=quality)
    return output.getvalue()


def oriented_photo(upload, *, formats=None):
    check_size(upload)
    upload.seek(0)
    with Image.open(upload, formats=formats) as source:
        check_size(upload, source)
        image = ImageOps.exif_transpose(source)
        edge = min(image.size)
        if image.width != image.height:
            left = (image.width - edge) // 2
            top = (image.height - edge) // 2
            image = image.crop((left, top, left + edge, top + edge))
        image.info.clear()
        return image
