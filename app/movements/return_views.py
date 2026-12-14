from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from accounts.access import employee_required
from catalog.addresses import PlaceTree
from catalog.labels import InvalidLabel
from catalog.models import Instance, Place
from scanning.input import scan_label
from scanning.scan_photos import ScanPhotoError

from .commands import MovementConflict
from .returns import (
    RETURN_SCAN, SCAN_ITEM, SCAN_PLACE, accept_item_label, accept_place_label,
    check_holder, get_return, new_return, return_instance,
)


def return_error(request, error):
    return render(request, "movements/return_error.html", {"error": str(error)}, status=409)


@employee_required
@require_POST
def start_return(request, number):
    instance = get_object_or_404(Instance, number=number)
    try:
        check_holder(instance, request.user.pk)
    except MovementConflict as error:
        return return_error(request, error)

    scan = new_return(instance)
    request.session[RETURN_SCAN] = scan
    return redirect("return_scan", number=number, key=scan["key"])


@employee_required
@require_http_methods(["GET", "HEAD", "POST"])
def return_scan(request, number, key):
    try:
        scan = get_return(request.session, number, key)
        instance = get_object_or_404(Instance, pk=scan["instance_id"], number=number)
        check_holder(instance, request.user.pk, scan)
    except MovementConflict as error:
        return return_error(request, error)

    scan_place = not scan["place_id"]
    if not scan_place and scan["item_scanned"]:
        place = get_object_or_404(Place, pk=scan["place_id"], number=scan["place_number"])
        place.address = PlaceTree().paths[place.pk]
        return render(
            request, "movements/return_confirm.html",
            {"instance": instance, "place": place, "key": key},
        )

    scan_error = None
    if request.method == "POST":
        try:
            label = scan_label(request)
            request.session[RETURN_SCAN] = (
                accept_place_label(scan, label) if scan_place else accept_item_label(scan, label)
            )
        except (InvalidLabel, ScanPhotoError) as error:
            scan_error = str(error)
        else:
            return redirect("return_scan", number=number, key=key)

    return render(request, "scanning/scanner.html", {
        "scan_title": "Сканировать место возврата" if scan_place else "Сканировать предмет для возврата",
        "scan_help": SCAN_PLACE if scan_place else SCAN_ITEM,
        "scan_url": reverse("return_scan", kwargs={"number": number, "key": key}),
        "scan_error": scan_error,
        "return_instance": instance,
        "return_step": 1 if scan_place else 2,
    })


@employee_required
@require_POST
def confirm_return(request, number, key):
    try:
        return_instance(
            actor_id=request.user.pk, number=number, key=key,
            place_number=request.POST.get("place"), session=request.session,
        )
    except MovementConflict as error:
        return return_error(request, error)
    return redirect("instance_card", number=number)
