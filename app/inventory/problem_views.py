import uuid
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.administration import manager_only
from .issues import (
    ACTIONS,
    ARCHIVED,
    FAULT,
    FOUND,
    MANAGEMENT,
    MISSING,
    OBSERVATIONS,
    apply_issue,
    followups,
)
from .labels import parse_label
from .models import Incident, Item, Place
from .services import Conflict
from .views import active_only, pack, unpack, ticket_url


@manager_only
def problems(request):
    return render(
        request,
        "inventory/problems.html",
        {
            "issues": Incident.objects.select_related(
                "event__actor", "event__item", "observed_place", "resolution"
            ).order_by("-pk")
        },
    )


@manager_only
def archive(request):
    return render(
        request,
        "inventory/archive.html",
        {
            "items": Item.objects.filter(archived=True)
            .defer("photo")
            .order_by("name", "pk")
        },
    )


@manager_only
@require_POST
def read_issue(request, pk):
    Incident.objects.filter(pk=pk, read_at=None).update(read_at=timezone.now())
    return redirect("incident", pk=pk)


@active_only
def incident(request, pk):
    report = get_object_or_404(
        Incident.objects.select_related(
            "event__item", "event__actor", "resolution", "observed_place"
        ),
        pk=pk,
    )
    if not request.user.can_manage and report.event.actor_id != request.user.pk:
        raise PermissionDenied
    item = report.event.item
    actions = followups(report, item, request.user)
    if item.technical != Item.Technical.READY and FAULT in actions:
        actions.remove(FAULT)
    return render(
        request,
        "inventory/incident.html",
        {"issue": report, "item": item, "actions": [(a, ACTIONS[a]) for a in actions]},
    )


def initial(request, item, action):
    report_id = request.GET.get("issue") or request.POST.get("issue")
    read = request.GET.get("scan") or request.POST.get("scan")
    if report_id:
        report = get_object_or_404(Incident, pk=report_id, event__item=item)
        if action not in followups(report, item, request.user):
            raise PermissionDenied
    elif action in MANAGEMENT:
        if not request.user.can_manage:
            raise PermissionDenied
    elif action == MISSING:
        if not request.user.can_work or item.archived or not item.place_id:
            raise PermissionDenied
    elif action in (FOUND, FAULT, ARCHIVED):
        proof = unpack(read or "", request.user)
        if (proof.get("step"), proof.get("item"), proof.get("version")) != (
            "item",
            item.pk,
            item.version,
        ):
            raise PermissionDenied
        if action == FAULT and item.holder_id not in (None, request.user.pk):
            raise Conflict("Зарегистрируйте находку прежде, чем сдавать чужой предмет.")
    else:
        raise PermissionDenied
    return {
        "actor": request.user.pk,
        "item": item.pk,
        "version": item.version,
        "health": item.technical,
        "action": action,
        "issue": int(report_id) if report_id else None,
        "key": str(uuid.uuid4()),
        "step": "report_details",
    }


@active_only
@require_http_methods(["GET", "POST"])
def problem_action(request, pk, action):
    if action not in ACTIONS:
        return HttpResponseBadRequest()
    item = get_object_or_404(Item, pk=pk)
    ticket = request.GET.get("ticket")
    try:
        data = (
            unpack(ticket, request.user) if ticket else initial(request, item, action)
        )
    except Conflict as exc:
        return render(
            request,
            "inventory/conflict.html",
            {"item": item, "message": str(exc)},
            status=409,
        )
    if (
        data.get("item") != pk
        or data.get("action") != action
        or data.get("step") not in ("report_details", "report_scan", "report_commit")
    ):
        raise PermissionDenied
    if action in MANAGEMENT and not request.user.can_manage:
        raise PermissionDenied
    ctx = {
        "item": item,
        "data": data,
        "title": ACTIONS[action],
        "conditions": Item.Technical.choices,
        "found": action in (FOUND, ARCHIVED),
        "retire": action == "retire",
        "restore": action == "restore",
        "required_note": action in MANAGEMENT,
    }

    def next_step(step):
        data["step"] = step
        return redirect(ticket_url("problem_action", pack(data), pk=pk, action=action))

    # Put the starting version in the form URL before the operator supplies any details.
    if ticket is None:
        return next_step("report_details")
    if request.method == "POST":
        if data["step"] == "report_details":
            data["note"] = request.POST.get("note", "").strip()
            data["basis"] = request.POST.get("basis", "")
            data["condition"] = request.POST.get("condition", "")
            data["finding"] = request.POST.get("finding", "")
            data["observation"] = request.POST.get("observation", "")
            if len(data["note"]) > 240 or (action in MANAGEMENT and not data["note"]):
                ctx["error"] = "Укажите основание длиной до 240 символов."
            elif (
                action == FOUND
                and data["finding"] == "wrong_place"
                and data["observation"] != "place"
            ):
                ctx["error"] = (
                    "Для находки в другом месте отсканируйте место обнаружения."
                )
            elif ctx["found"] and data["observation"] not in ("outside", "place"):
                ctx["error"] = "Укажите, где обнаружен предмет."
            else:
                if action == MISSING:
                    data["place"] = item.place_id
                scan = action in ("restore", "place_found", "zone_found", FAULT) or (
                    ctx["found"] and data["observation"] == "place"
                )
                return next_step("report_scan" if scan else "report_commit")
        elif data["step"] == "report_scan":
            code = parse_label(request.POST.get("code", ""))
            place = (
                Place.objects.filter(pk=code[1]).first()
                if code and code[0] == "place"
                else None
            )
            if not place:
                ctx["error"] = "Сейчас требуется метка зарегистрированного места."
            elif action in (FAULT, "zone_found") and not place.is_zone:
                ctx["error"] = "Для сдачи отсканируйте зону администратора."
            elif action == "place_found" and (
                place.is_zone
                or (
                    not item.permits(place)
                    and not (request.user.can_manage and data["note"])
                )
            ):
                ctx["error"] = "Выберите разрешённое обычное место."
            else:
                data["place"] = place.pk
                return next_step("report_commit")
        else:
            try:
                event = apply_issue(request.user.pk, data)
            except Conflict as exc:
                return render(
                    request,
                    "inventory/conflict.html",
                    {"item": item, "message": str(exc)},
                    status=409,
                )
            if (
                action == MISSING
                and event.actor_id != request.user.pk
                and not request.user.can_manage
            ):
                messages.info(request, "Отсутствие этого предмета уже отмечено.")
                return redirect("item", pk=pk)
            if action in OBSERVATIONS or action == FAULT:
                return redirect("incident", pk=event.report.pk)
            return redirect("receipt", key=event.request_key)
    ctx["place"] = Place.objects.filter(pk=data.get("place")).first()
    return render(request, "inventory/problem_action.html", ctx)
