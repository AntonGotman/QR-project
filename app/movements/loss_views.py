from uuid import UUID, uuid4

from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST, require_safe

from accounts.access import employee_required
from catalog.models import Instance
from catalog.views import render_instance_card

from .commands import MovementConflict
from .loss import check_loss_holder, report_instance_loss


@employee_required
@require_safe
def loss_confirmation(request, number):
    instance = get_object_or_404(Instance, number=number)
    try:
        check_loss_holder(instance, request.user.pk)
    except MovementConflict as error:
        return render_instance_card(request, number, error=str(error), status=409)
    if instance.is_lost:
        return redirect("my_items")

    return render(request, "movements/loss_confirmation.html", {"instance": instance, "key": uuid4()})


@employee_required
@require_POST
def confirm_loss(request, number):
    try:
        key = UUID(request.POST.get("key", ""))
        position_version = int(request.POST.get("position_version", ""))
    except ValueError:
        return render_instance_card(
            request, number, error="Откройте подтверждение утери заново.", status=400,
        )

    try:
        report_instance_loss(
            actor_id=request.user.pk, number=number, key=key, position_version=position_version,
        )
    except MovementConflict as error:
        return render_instance_card(request, number, error=str(error), status=409)
    return redirect("my_items")
