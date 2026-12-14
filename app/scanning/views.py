from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.access import employee_required
from catalog.labels import PLACE, InvalidLabel
from catalog.models import Place
from movements.scan import clear_take_scan, remember_take_scan

from .input import scan_label, scanned_instance
from .scan_photos import ScanPhotoError


@employee_required
@require_http_methods(["GET", "HEAD", "POST"])
def scanner(request):
    if request.method != "POST":
        if request.method == "GET":
            clear_take_scan(request.session)
        return render(request, "scanning/scanner.html")

    try:
        label = scan_label(request)
        if label.kind == PLACE:
            clear_take_scan(request.session)
            if not Place.objects.filter(number=label.number).exists():
                raise InvalidLabel("Место с таким номером не найдено. Проверьте метку места.")
            return redirect("place_register", number=label.number)
        instance = scanned_instance(label)
    except (InvalidLabel, ScanPhotoError) as error:
        clear_take_scan(request.session)
        return render(request, "scanning/scanner.html", {"scan_error": str(error)})
    remember_take_scan(request.session, instance)
    return redirect("instance_card", number=instance.number)
