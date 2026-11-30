from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.access import employee_required
from catalog.labels import PLACE, InvalidLabel
from catalog.models import Instance
from movements.scan import clear_take_scan, remember_take_scan

from .input import scan_label
from .scan_photos import ScanPhotoError


@employee_required
@require_http_methods(["GET", "HEAD", "POST"])
def scanner(request):
    if request.method != "POST":
        if request.method == "GET":
            clear_take_scan(request.session)
        return render(request, "scanning/scanner.html")

    try:
        instance = scanned_instance(scan_label(request))
    except (InvalidLabel, ScanPhotoError) as error:
        clear_take_scan(request.session)
        return render(request, "scanning/scanner.html", {"scan_error": str(error)})
    remember_take_scan(request.session, instance)
    return redirect("instance_card", number=instance.number)


def scanned_instance(label):
    if label.kind == PLACE:
        raise InvalidLabel("Это метка места. Сканируйте метку на предмете.")
    instance = Instance.objects.only("number", "position_version").filter(number=label.number).first()
    if instance is None:
        raise InvalidLabel("Предмет с таким номером не найден. Проверьте метку и повторите.")
    return instance
