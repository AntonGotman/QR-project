from io import BytesIO

from django import forms
from PIL import Image, ImageOps, UnidentifiedImageError


def jpeg_image(file):
    if file.size > 5 * 1024 * 1024:
        raise forms.ValidationError("Максимальный размер файла — 5 МБ.")
    try:
        with Image.open(file, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 16_000_000:
                raise forms.ValidationError("Разрешение фотографии слишком велико.")
            image.thumbnail((1024, 1024))
            clean = ImageOps.exif_transpose(image).convert("RGB")
            result = BytesIO()
            clean.save(result, format="JPEG", quality=85)
            return result.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ):
        raise forms.ValidationError("Не удалось прочитать фотографию.")
