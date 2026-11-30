from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from accounts.access import can_take_instance, employee_required
from movements.models import MovementEvent
from movements.scan import take_key_for

from .models import Instance, Place


@employee_required
@require_safe
def instance_card(request, number):
    return render_instance_card(request, number)


def render_instance_card(request, number, *, error=None, status=200, administrator=False):
    instance = get_object_or_404(Instance.objects.select_related("place", "holder"), number=number)
    may_take = instance.is_available and can_take_instance(request.user)
    history = MovementEvent.objects.filter(operation__instance=instance).select_related(
        "operation__actor", "from_place", "operation__to_place", "previous_holder",
    )
    return render(
        request, "catalog/instance_card.html",
        {
            "instance": instance, "history": history, "error": error, "may_take": may_take,
            "take_key": take_key_for(request.session, instance) if may_take else None,
            "administrator": administrator,
            "place_route": "catalog_place" if administrator else "place_register",
        },
        status=status,
    )


@employee_required
@require_safe
def place_register(request, number):
    return render_place_register(request, number)


def render_place_register(request, number, *, administrator=False):
    place = get_object_or_404(Place, number=number)
    instances = place.instance_set.order_by("number")
    return render(request, "catalog/place_register.html", {
        "place": place, "instances": instances, "administrator": administrator,
        "instance_route": "catalog_instance" if administrator else "instance_card",
    })
