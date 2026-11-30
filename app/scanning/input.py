from catalog.labels import MAX_LABEL_LENGTH, PLACE, InvalidLabel, read_label
from catalog.models import Instance

from .scan_photos import read_qr


def scan_label(request):
    photo = request.FILES.get("photo")
    code = read_qr(photo) if photo else request.POST.get("code", "")
    if not code or len(code) > MAX_LABEL_LENGTH:
        raise InvalidLabel("Не удалось прочитать метку. Повторите сканирование.")
    return read_label(code)


def scanned_instance(label):
    if label.kind == PLACE:
        raise InvalidLabel("Это метка места. Сканируйте метку на предмете.")
    instance = Instance.objects.only("number", "position", "position_version").filter(number=label.number).first()
    if instance is None:
        raise InvalidLabel("Предмет с таким номером не найден. Проверьте метку и повторите.")
    return instance
