from catalog.labels import MAX_LABEL_LENGTH, InvalidLabel, read_label

from .scan_photos import read_qr


def scan_label(request):
    photo = request.FILES.get("photo")
    code = read_qr(photo) if photo else request.POST.get("code", "")
    if not code or len(code) > MAX_LABEL_LENGTH:
        raise InvalidLabel("Не удалось прочитать метку. Повторите сканирование.")
    return read_label(code)
