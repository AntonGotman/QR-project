from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.access import approved_for, catalog_access_required
from accounts.models import AccessProfile
from catalog.labels import PLACE, InvalidLabel
from catalog.models import Place
from movements.scan import clear_pending_scans, remember_take_scan

from .input import scan_label, scanned_instance
from .scan_photos import ScanPhotoError


@catalog_access_required
@require_http_methods(["GET", "HEAD", "POST"])
def scanner(request):
    administrator = approved_for(request.user, AccessProfile.Role.ADMINISTRATOR)
    if request.method != "HEAD":
        clear_pending_scans(request.session)
    if request.method != "POST":
        return render(request, "scanning/scanner.html")

    try:
        label = scan_label(request)
        if label.kind == PLACE:
            if not Place.objects.filter(number=label.number).exists():
                raise InvalidLabel("Место с таким номером не найдено. Проверьте метку места.")
            return redirect("catalog_place" if administrator else "place_register", number=label.number)
        instance = scanned_instance(label)
    except (InvalidLabel, ScanPhotoError) as error:
        return render(request, "scanning/scanner.html", {"scan_error": str(error)})
    if administrator:
        return redirect("catalog_instance", number=instance.number)
    remember_take_scan(request.session, instance)
    return redirect("instance_card", number=instance.number)
