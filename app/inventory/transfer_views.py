import uuid
from urllib.parse import urlencode
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from .labels import parse_label
from .models import Item, Transfer
from .services import Conflict
from .transfers import create_group, expire, update_group
from .views import pack, unpack, worker_only


@worker_only
def inbox(request):
    expire()
    groups = (
        Transfer.objects.filter(Q(sender=request.user) | Q(receiver=request.user))
        .select_related("sender", "receiver")
        .annotate(item_count=Count("lines"))
        .order_by("-created_at")
    )
    return render(request, "inventory/transfers.html", {"groups": groups})


@worker_only
@require_http_methods(["GET", "POST"])
def start(request):
    held = (
        Item.objects.filter(
            holder=request.user, archived=False, technical=Item.Technical.READY
        )
        .order_by("pk")
        .defer("photo")
    )
    context = {"held": held}
    if request.method == "POST":
        token = request.POST.get("draft")
        if token:
            draft = unpack(token, request.user)
            if draft["step"] != "transfer":
                raise PermissionDenied
            context["draft"] = token
            context["selected"] = [i[2] for i in draft["selection"]]
            target = parse_label(request.POST.get("code", ""))
            try:
                if not target or target[0] != "us":
                    raise Conflict(
                        "Для передачи требуется персональная метка получателя."
                    )
                group = create_group(request.user.pk, target[1], draft)
                return redirect(
                    reverse("transfer", args=[group.pk])
                    + "?"
                    + urlencode({"screen": group.screen})
                )
            except Conflict as exc:
                context["error"] = str(exc)
        else:
            ids = request.POST.getlist("items")
            selected = [[i.pk, i.version, str(i)] for i in held if str(i.pk) in ids]
            if selected and len(selected) == len(set(ids)):
                context["draft"] = pack(
                    {
                        "step": "transfer",
                        "actor": request.user.pk,
                        "key": str(uuid.uuid4()),
                        "lines": [s[:2] for s in selected],
                        "selection": selected,
                    }
                )
                context["selected"] = [i[2] for i in selected]
            else:
                context["error"] = "Выберите хотя бы один свой предмет."
    return render(request, "inventory/transfer_start.html", context)


@worker_only
@require_http_methods(["GET", "POST"])
def detail(request, pk):
    error = ""
    if request.method == "POST":
        try:
            group = update_group(
                pk,
                request.user.pk,
                "accept",
                scanned=parse_label(request.POST.get("code", "")),
            )
            return redirect("transfer", pk=group.pk)
        except Conflict as exc:
            error = str(exc)
    group = update_group(pk, request.user.pk, "status")
    screen = request.GET.get("screen", "")
    live = request.user.pk == group.sender_id and screen == str(group.screen)
    return render(
        request,
        "inventory/transfer.html",
        {"group": group, "lines": group.lines.select_related("item").defer("item__photo"),
         "live": live, "error": error},
    )


@worker_only
@require_POST
def signal(request, pk, action):
    group = update_group(pk, request.user.pk, action, screen=request.POST.get("screen"))
    return JsonResponse({"state": group.state})
