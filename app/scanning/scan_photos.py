import zxingcpp
from PIL import Image
from pillow_heif import register_heif_opener


register_heif_opener()
MAX_PHOTO_BYTES = 16 * 1024 * 1024


class ScanPhotoError(Exception):
    """A photo problem the operator can correct and retry."""


def read_qr(photo):
    if not photo:
        raise ScanPhotoError("Выберите фото с QR-кодом.")
    if photo.size > MAX_PHOTO_BYTES:
        raise ScanPhotoError("Фото больше 16 МБ. Обрежьте снимок вокруг метки.")

    try:
        with Image.open(photo, formats=["JPEG", "PNG", "WEBP", "HEIF"]) as image:
            if image.width * image.height > 50_000_000:
                raise ScanPhotoError("Разрешение больше 50 Мп. Обрежьте снимок вокруг метки.")
            image.thumbnail((3200, 3200))
            if image.has_transparency_data:
                rgba = image.convert("RGBA")
                gray = Image.new("L", image.size, "white")
                gray.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
            else:
                gray = image.convert("L")
    except (OSError, ValueError, EOFError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ScanPhotoError("Не удалось открыть фото. Выберите JPEG, PNG, WebP или HEIC.") from exc

    codes = zxingcpp.read_barcodes(gray, formats=zxingcpp.BarcodeFormat.QRCode)
    if not codes:
        raise ScanPhotoError("QR-код не найден. Снимите метку крупнее, целиком и без бликов.")
    if len(codes) != 1:
        raise ScanPhotoError("На фото несколько QR-кодов. Обрежьте фото или снимите метку заново.")
    return codes[0].text
