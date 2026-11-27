"""Permanent deletion of unused catalog records, without deleting audit history."""
import re

from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError
from django.http import HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from accounts.administration import manager_only
from .catalog import describe
from .models import Event, Item, Observation, Stocktake, TransferLine, UsePeriod
from .services import catalog_manager

ACTION = "Удаление · Карточка предмета"
CATALOG_EVENTS = ("Создание · Карточка предмета", "Изменение · Карточка предмета",
                  "Замена правил категории")
SALT = "inventory-delete-v1"
LIMIT = 100


def selected_ids(values):
    if not values or len(values) > LIMIT or any(not re.fullmatch(r"[1-9][0-9]{0,17}", value) for value in values):
        return None
    return sorted(set(map(int, values)))


def collect(ids, lock=False):
    qs = Item.objects.filter(pk__in=ids).defer("photo").order_by("pk")
    if lock:
        qs = qs.select_for_update()
    return list(qs)


def fingerprint(items):
    return [[i.pk, i.public_number, i.version, i.catalog_revision] for i in items]


def blockers(items):
    ids = [i.pk for i in items]
    used = set(Event.objects.filter(item_id__in=ids).filter(
        ~Q(action__in=CATALOG_EVENTS) | Q(sequence__isnull=False) | Q(period__isnull=False)
        | Q(transfer__isnull=False) | Q(report__isnull=False) | Q(resolved_incidents__isnull=False)
    ).values_list("item_id", flat=True))
    for model in (UsePeriod, TransferLine, Observation):
        used.update(model.objects.filter(item_id__in=ids).values_list("item_id", flat=True))
    # An open stocktake keeps its own baseline even before observations exist.
    for baseline in Stocktake.objects.filter(closed=None).values_list("baseline", flat=True).iterator():
        used.update(row["item"] for row in baseline if row["item"] in ids)
    result = []
    for i in items:
        reason = ""
        if i.holder_id or i.period_id:
            reason = "Предмет находится у сотрудника."
        elif i.place_id:
            reason = "Предмет имеет зарегистрированное место."
        elif i.archived or i.missing or i.technical != Item.Technical.READY or i.version or i.pk in used:
            reason = "Предмет участвовал в учётных операциях. Используйте списание."
        result.append({"item": i, "reason": reason})
    return result


def page(request, items, *, error="", status=200, retry=False):
    rows = blockers(items)
    allowed = bool(items) and (not error or retry) and not any(row["reason"] for row in rows)
    token = signing.dumps({"actor": request.user.pk, "items": fingerprint(items)}, salt=SALT) if allowed else ""
    return render(request, "inventory/delete_items.html", {
        "rows": rows, "allowed": allowed, "token": token, "error": error,
        "single": items[0] if len(items) == 1 else None,
    }, status=status)


@manager_only
@never_cache
@require_http_methods(["GET", "POST"])
def review(request):
    if request.method == "GET":
        ids = selected_ids(request.GET.getlist("item"))
        if not ids or len(ids) != 1:
            return HttpResponseBadRequest("Выберите предметы.")
        items = collect(ids)
        return page(request, items, error="" if len(items) == len(ids) else "Некоторые карточки уже удалены.",
                    status=200 if len(items) == len(ids) else 404)
    if request.POST.get("stage") != "confirm":
        ids = selected_ids(request.POST.getlist("items"))
        if not ids:
            return HttpResponseBadRequest("Выберите предметы.")
        items = collect(ids)
        return page(request, items, error="" if len(items) == len(ids) else "Некоторые карточки уже удалены.",
                    status=200 if len(items) == len(ids) else 409)

    try:
        data = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=600)
        if data["actor"] != request.user.pk:
            raise ValueError
        expected = data["items"]
        ids = selected_ids([str(row[0]) for row in expected])
        if not ids:
            raise ValueError
    except (signing.BadSignature, KeyError, TypeError, ValueError, IndexError):
        return page(request, [], error="Подтверждение устарело. Выберите предметы заново.", status=409)
    if request.POST.get("ack") != "yes":
        return page(request, collect(ids), error="Подтвердите окончательное удаление.", status=400, retry=True)
    try:
        with transaction.atomic():
            actor = catalog_manager(request.user.pk)
            items = collect(ids, lock=True)
            if fingerprint(items) != expected or any(row["reason"] for row in blockers(items)):
                return page(request, items, error="Состояние предметов изменилось. Проверьте выбор заново.", status=409)
            for item in items:
                subject = str(item)
                before = describe(item)
                # These are catalog events only. Preserve the records, names, IDs and prior data.
                Event.objects.filter(item=item).update(item=None)
                Event.objects.create(actor=actor, subject=subject, action=ACTION, before=before,
                                     arguments={"deleted_public_number": item.public_number})
                item.delete()
    except ProtectedError:
        return page(request, collect(ids), error="Удаление недоступно: обнаружены связанные учётные записи.", status=409)
    messages.success(request, "Выбранные карточки удалены.")
    return redirect("workspace")
