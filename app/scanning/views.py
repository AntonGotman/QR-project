from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from accounts.access import employee_required
from catalog.labels import InvalidLabel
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
        instance = scanned_instance(scan_label(request))
    except (InvalidLabel, ScanPhotoError) as error:
        clear_take_scan(request.session)
        return render(request, "scanning/scanner.html", {"scan_error": str(error)})
    remember_take_scan(request.session, instance)
    return redirect("instance_card", number=instance.number)
