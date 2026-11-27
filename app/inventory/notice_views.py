import uuid
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from accounts.administration import manager_only
from accounts.models import User
from .issues import send_notice
from .models import Notice
from .services import catalog_manager, Conflict
from .views import active_only, pack, unpack


@active_only
def notices(request):
    return render(
        request,
        "inventory/notices.html",
        {
            "notices": request.user.notices.select_related("sender", "event").order_by(
                "-pk"
            )
        },
    )


def notice_state(request):
    if not request.user.is_authenticated:
        return JsonResponse({"active": False}, status=401)
    u = request.user
    unread = u.notices.filter(acknowledged_at=None)
    if u.status != User.Status.ACTIVE:
        unread = unread.none()
    cursor = request.GET.get("after", "0")
    if not cursor.isascii() or not cursor.isdigit() or len(cursor) > 19:
        return HttpResponseBadRequest()
    new = unread.filter(pk__gt=int(cursor)).order_by("pk")[:5]
    return JsonResponse(
        {
            "status": u.status,
            "limited": u.finish_required,
            "unread": unread.count(),
            "notices": [
                {"id": n.pk, "title": n.get_kind_display(), "text": n.text} for n in new
            ],
        }
    )


@manager_only
@require_http_methods(["GET", "POST"])
def send(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target.status == User.Status.DELETED:
        return redirect("employee_status", us=target.us)
    ctx = {
        "target": target,
        "sent": target.notices.exclude(kind=Notice.Kind.SYSTEM)
        .select_related("sender", "released_by")
        .order_by("-pk"),
    }
    if request.method == "POST":
        data = unpack(request.POST.get("ticket", ""), request.user)
        if (
            data.get("step") not in ("notice_form", "notice_empty")
            or data.get("target") != pk
        ):
            raise PermissionDenied
        if data["step"] == "notice_form":
            kind = request.POST.get("kind")
            text = request.POST.get("text", "").strip()
            if (
                kind not in (Notice.Kind.INFO, Notice.Kind.WARNING, Notice.Kind.FINISH)
                or len(text) > 1000
            ):
                return HttpResponseBadRequest()
            data.update(kind=kind, text=text)
            if not text:
                data["step"] = "notice_empty"
                return render(
                    request,
                    "inventory/send_notice.html",
                    {**ctx, "empty": True, "ticket": pack(data)},
                )
        try:
            result = send_notice(
                request.user.pk, target.pk, data["kind"], data["text"], data["key"]
            )
        except Conflict as exc:
            return HttpResponseBadRequest(str(exc))
        if result is None:
            return HttpResponseForbidden("Учётная запись admin защищена.")
        messages.success(request, "Обращение отправлено.")
        return redirect("send_notice", pk=pk)
    ctx["ticket"] = pack(
        {
            "step": "notice_form",
            "actor": request.user.pk,
            "target": pk,
            "key": str(uuid.uuid4()),
        }
    )
    return render(request, "inventory/send_notice.html", ctx)


@active_only
@require_POST
def acknowledge(request, pk):
    get_object_or_404(Notice, pk=pk, recipient=request.user)
    Notice.objects.filter(pk=pk, recipient=request.user, acknowledged_at=None).update(
        acknowledged_at=timezone.now()
    )
    return redirect("notices")


@manager_only
@require_POST
@transaction.atomic
def release(request, pk):
    actor = catalog_manager(request.user.pk)
    notice = get_object_or_404(
        Notice.objects.select_for_update(), pk=pk, kind=Notice.Kind.FINISH
    )
    target = User.objects.select_for_update().get(pk=notice.recipient_id)
    if not notice.released_at:
        notice.released_at, notice.released_by = timezone.now(), actor
        notice.save(update_fields=["released_at", "released_by"])
    target.finish_required = target.notices.filter(
        kind=Notice.Kind.FINISH, released_at=None
    ).exists()
    target.save(update_fields=["finish_required"])
    return redirect("send_notice", pk=target.pk)
