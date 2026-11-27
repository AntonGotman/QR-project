import re
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.http import require_GET
from .views import worker_only
from .models import Item, Place


@worker_only
@require_GET
def favorites(request):
    keys = request.GET.get("ids", "").split(",")[:50]
    records = []
    for entity, model in (("item", Item), ("place", Place)):
        ids = [int(k.split(":")[1]) for k in keys if re.fullmatch(entity + r":[1-9][0-9]{0,17}", k)]
        qs = model.objects.filter(pk__in=ids)
        if entity == "item":
            qs = qs.filter(archived=False)
        for obj in qs.only("pk", "name", "public_number"):
            records.append({"key": f"{entity}:{obj.pk}", "label": str(obj), "url": reverse(entity, args=[obj.pk])})
    response = JsonResponse(records, safe=False)
    response["Cache-Control"] = "private, no-store"
    return response
