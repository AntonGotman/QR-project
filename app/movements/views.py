from uuid import UUID

from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST, require_safe

from accounts.access import TAKE_INSTANCE, VIEW_INSTANCE, approved_for, employee_required
from accounts.models import AccessProfile
from catalog.models import Instance
from catalog.views import render_instance_card

from .commands import MovementConflict
from .models import MovementOperation
from .scan import SCAN_REQUIRED, TAKE_SCAN
from .take import take_instance


@employee_required
@require_POST
@permission_required(TAKE_INSTANCE, raise_exception=True)
def take(request, number):
    try:
        key = UUID(request.POST.get("key", ""))
    except ValueError:
        return render_instance_card(request, number, error=SCAN_REQUIRED, status=400)

    try:
        outcome = take_instance(
            actor_id=request.user.pk, number=number, key=key, scan=request.session.get(TAKE_SCAN)
        )
    except MovementConflict as error:
        return render_instance_card(request, number, error=str(error), status=409)

    if outcome == MovementOperation.Outcome.ALREADY_HELD:
        return render_instance_card(request, number, error="Этот предмет уже выдан.", status=409)
    return redirect("instance_card", number=number)


@login_required
@require_safe
def my_items(request):
    administrator = approved_for(request.user, AccessProfile.Role.ADMINISTRATOR)
    if not administrator and not request.user.has_perm(VIEW_INSTANCE):
        raise PermissionDenied
    instances = Instance.objects.filter(holder=request.user).order_by("number")
    return render(request, "movements/my_items.html", {
        "instances": instances, "instance_route": "catalog_instance" if administrator else "instance_card",
        "scanner_route": "intake_scan" if administrator else "scanner",
    })
