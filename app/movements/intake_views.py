from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from accounts.access import administrator_required
from catalog.labels import InvalidLabel
from catalog.models import Instance, Place, validate_public_number
from scanning.input import scan_label, scanned_instance
from scanning.scan_photos import ScanPhotoError

from .commands import MovementConflict
from .intake import (
    DESK_REQUIRED, check_intake_position, intake_instance, new_intake_scan, require_intake_scan,
)
from .models import MovementOperation
from .scan import INTAKE_SCAN, clear_pending_scans


class IntakeForm(forms.Form):
    desk_number = forms.CharField(validators=[validate_public_number], widget=forms.HiddenInput)
    reason = forms.CharField(
        label="Причина", max_length=MovementOperation._meta.get_field("reason").max_length,
        widget=forms.Textarea(attrs={"rows": 3}),
    )


def intake_error(request, error, *, register_desk=False):
    return render(request, "movements/intake_error.html", {
        "error": str(error), "register_desk": register_desk,
    }, status=409)


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def intake_scan(request):
    if request.method != "HEAD":
        clear_pending_scans(request.session)
    desk = Place.objects.filter(inspection_desk=True).first()
    if desk is None:
        return intake_error(request, DESK_REQUIRED, register_desk=True)

    scan_error = None
    if request.method == "POST":
        try:
            instance = scanned_instance(scan_label(request))
            check_intake_position(instance)
        except (InvalidLabel, ScanPhotoError, MovementConflict) as error:
            scan_error = str(error)
        else:
            scan = new_intake_scan(instance, desk)
            request.session[INTAKE_SCAN] = scan
            return redirect("intake_confirmation", number=instance.number, key=scan["key"])
    return render(request, "scanning/scanner.html", {
        "scan_title": "Принять предмет на стол", "scan_url": reverse("intake_scan"),
        "close_url": reverse("inspection_desk"),
        "scan_help": "Сканируйте метку физически доставленного предмета.", "scan_error": scan_error,
    })


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def intake_confirmation(request, number, key):
    if request.method == "POST" and "cancel" in request.POST:
        if request.session.get(INTAKE_SCAN, {}).get("key") == str(key):
            request.session.pop(INTAKE_SCAN, None)
        return redirect("inspection_desk")
    form = IntakeForm(request.POST) if request.method == "POST" else None
    try:
        if form is not None and form.is_valid():
            intake_instance(
                actor_id=request.user.pk, number=number, key=key, session=request.session, **form.cleaned_data,
            )
            active_scan = request.session.get(INTAKE_SCAN, {})
            if active_scan.get("key") == str(key):
                request.session.pop(INTAKE_SCAN, None)
                messages.success(request, "Предмет принят на стол администратора.")
            return redirect("catalog_instance", number=number)

        scan = require_intake_scan(request.session, number, key)
        instance = get_object_or_404(Instance.objects.select_related("holder"), pk=scan["instance_id"], number=number)
        check_intake_position(instance, scan)
        desk = Place.objects.filter(number=scan["desk_number"], inspection_desk=True).first()
        if desk is None:
            return intake_error(request, DESK_REQUIRED, register_desk=True)
    except MovementConflict as error:
        return intake_error(request, error)

    return render(request, "movements/intake_confirmation.html", {
        "instance": instance, "desk": desk,
        "form": form if form is not None else IntakeForm(initial={"desk_number": desk.number}),
    }, status=400 if form is not None else 200)
