from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.access import employee_required
from catalog.labels import MAX_LABEL_LENGTH, PLACE, InvalidLabel, read_label
from catalog.models import Instance
from movements.scan import clear_take_scan, remember_take_scan

from .scan_photos import ScanPhotoError, read_qr


@employee_required
@require_http_methods(["GET", "HEAD", "POST"])
def scanner(request):
    if request.method != "POST":
        if request.method == "GET":
            clear_take_scan(request.session)
        return render(request, "scanning/scanner.html")

    try:
        photo = request.FILES.get("photo")
        code = read_qr(photo) if photo else request.POST.get("code", "")
        instance = scanned_instance(code)
    except (InvalidLabel, ScanPhotoError) as error:
        clear_take_scan(request.session)
        return render(request, "scanning/scanner.html", {"scan_error": str(error)})
    remember_take_scan(request.session, instance)
    return redirect("instance_card", number=instance.number)


def scanned_instance(code):
    if not code or len(code) > MAX_LABEL_LENGTH:
        raise InvalidLabel("Не удалось прочитать метку. Повторите сканирование предмета.")

    label = read_label(code)
    if label.kind == PLACE:
        raise InvalidLabel("Это метка места. Сканируйте метку на предмете.")
    instance = Instance.objects.only("number").filter(number=label.number).first()
    if instance is None:
        raise InvalidLabel("Предмет с таким номером не найден. Проверьте метку и повторите.")
    return instance
