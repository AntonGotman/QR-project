from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.access import employee_required
from catalog.labels import MAX_LABEL_LENGTH, PLACE, InvalidLabel, read_label
from catalog.models import Instance

from .scan_photos import ScanPhotoError, read_qr


@employee_required
@require_http_methods(["GET", "HEAD", "POST"])
def scanner(request):
    if request.method != "POST":
        return render(request, "scanning/scanner.html")

    try:
        photo = request.FILES.get("photo")
        code = read_qr(photo) if photo else request.POST.get("code", "")
        number = scanned_instance_number(code)
    except (InvalidLabel, ScanPhotoError) as error:
        return render(request, "scanning/scanner.html", {"scan_error": str(error)})
    return redirect("instance_card", number=number)


def scanned_instance_number(code):
    if not code or len(code) > MAX_LABEL_LENGTH:
        raise InvalidLabel("Не удалось прочитать метку. Повторите сканирование предмета.")

    label = read_label(code)
    if label.kind == PLACE:
        raise InvalidLabel("Это метка места. Сканируйте метку на предмете.")
    if not Instance.objects.filter(number=label.number).exists():
        raise InvalidLabel("Предмет с таким номером не найден. Проверьте метку и повторите.")
    return label.number
