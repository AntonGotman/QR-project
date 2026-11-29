from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_safe

from accounts.access import employee_required

from .models import Instance


@employee_required
@require_safe
def instance_card(request, number):
    instance = get_object_or_404(Instance.objects.select_related("place"), number=number)
    return render(request, "catalog/instance_card.html", {"instance": instance})
