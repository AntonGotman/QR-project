import re
import csv
from difflib import SequenceMatcher
from hashlib import sha256
import uuid
from io import BytesIO
from functools import wraps
from urllib.parse import urlencode, urlsplit

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.paginator import Paginator
from django.core.exceptions import PermissionDenied
from django.db.models import BooleanField, Case, Count, Q, Value, When
from django.db.models.functions import Mod
from django.core.cache import cache
from django.utils.dateparse import parse_date
from config.ui_language import ui
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from PIL import Image, UnidentifiedImageError

from accounts.administration import manager_only
from accounts.models import User
from .labels import parse_label, public_number, qr_svg
from .models import Category, Event, Incident, Item, Place
from .scan_photos import ScanPhotoError, read_qr
from .services import ACTIONS, Action, Conflict, available_actions, record_movement


def worker_only(view):
    @wraps(view)
    @login_required
    def checked(request, *args, **kwargs):
        if not request.user.can_work:
            return render(request, "restricted.html", status=403)
        return view(request, *args, **kwargs)

    return checked


def active_only(view):
    @wraps(view)
    @login_required
    def checked(request, *args, **kwargs):
        if request.user.status != User.Status.ACTIVE:
            return render(request, "restricted.html", status=403)
        return view(request, *args, **kwargs)

    return checked


def items():
    return (
        Item.objects.filter(archived=False)
        .select_related("place", "holder", "category", "period")
        .defer("photo", "place__photo")
        .annotate(has_catalog_photo=Case(When(photo__isnull=False, then=Value(True)), default=Value(False), output_field=BooleanField()))
    )


@worker_only
def search(request):
    query = request.GET.get("q", "").strip()[:200]
    category = request.GET.get("category", "")
    place = request.GET.get("place", "")
    state = request.GET.get("state", "")
    sort = request.GET.get("sort", "name")
    orders = {"name": ("name", "pk"), "number": ("public_number", "pk"), "category": ("category__name", "name", "pk")}
    if sort not in orders:
        sort = "name"
    layout = request.GET.get("layout", "list")
    if layout not in ("list", "grid"):
        layout = "list"
    results = items()
    locations = Place.objects.select_related("kind").defer("photo")
    number = re.fullmatch(r"(?:(П|М)-)?([1-9][0-9]{0,17})", query.upper())
    public = public_number(query)
    if public is not None:
        results = results.filter(public_number=public)
        locations = locations.filter(public_number=public)
    elif re.fullmatch(r"[0-9]{4}", query):
        results = results.annotate(id_suffix=Mod("public_number", Value(10000))).filter(id_suffix=int(query))
        locations = locations.annotate(id_suffix=Mod("public_number", Value(10000))).filter(id_suffix=int(query))
    elif number:
        prefix, pk = number.groups()
        results = results.none() if prefix == "М" else results.filter(pk=pk)
        locations = locations.none() if prefix == "П" else locations.filter(pk=pk)
    for field, value in (("category_id", category), ("place_id", place)):
        if value:
            if not re.fullmatch(r"[1-9][0-9]{0,17}", value):
                return HttpResponseBadRequest("Неизвестный фильтр.")
            results = results.filter(**{field: value})
    available = Q(
        holder=None, place__isnull=False, technical=Item.Technical.READY, missing=False
    )
    if state == "available":
        results = results.filter(available)
    elif state == "busy":
        results = results.filter(holder__isnull=False)
    elif state == "unavailable":
        results = results.exclude(available)
    elif state:
        return HttpResponseBadRequest("Неизвестный фильтр.")
    if not query or category or place or state:
        locations = locations.none()
    approximate = False
    if query and public is None and not number and not re.fullmatch(r"[0-9]{4}", query):
        tokens = query.split()[:12]
        exact_items, exact_places = results, locations
        for token in tokens:
            exact_items = exact_items.filter(Q(name__icontains=token) | Q(description__icontains=token) | Q(category__name__icontains=token))
            exact_places = exact_places.filter(Q(name__icontains=token) | Q(description__icontains=token) | Q(kind__name__icontains=token))
        # Bounded typo fallback only when no exact result exists.
        if not exact_items.exists() and not exact_places.exists() and all(len(t) >= 4 for t in tokens):
            def similar_ids(qs):
                found = []
                for pk, name in qs.order_by("pk").values_list("pk", "name")[:2000]:
                    words = name.casefold().split()
                    if all(any(SequenceMatcher(None, t.casefold(), word).ratio() >= .78 for word in words) for t in tokens):
                        found.append(pk)
                return found
            results = results.filter(pk__in=similar_ids(results))
            locations = locations.filter(pk__in=similar_ids(locations))
            approximate = True
        else:
            results, locations = exact_items, exact_places
    item_page = Paginator(results.order_by(*orders[sort]), 30).get_page(request.GET.get("page"))
    location_page = Paginator(locations.order_by("name", "pk"), 30).get_page(request.GET.get("place_page"))
    params = {"q": query, "category": category, "place": place, "state": state, "sort": sort, "layout": layout}
    catalog_params = urlencode({**params, "place_page": location_page.number})
    location_params = urlencode({**params, "page": item_page.number})
    return render(
        request,
        "inventory/search.html",
        {
            "items": item_page.object_list,
            "item_page": item_page,
            "location_page": location_page,
            "catalog_params": catalog_params,
            "location_params": location_params,
            "sort": sort,
            "layout": layout,
            "filters_active": bool(category or place or state),
            "approximate": approximate,
            "result_count": item_page.paginator.count + location_page.paginator.count,
            "filter_chips": [
                {"label": label, "url": reverse("workspace") + "?" + urlencode({k: v for k,v in params.items() if k != field})}
                for field,label in (
                    ("category", Category.objects.filter(pk=category).values_list("name", flat=True).first() if category else ""),
                    ("place", Place.objects.filter(pk=place).values_list("name", flat=True).first() if place else ""),
                    ("state", {"available": "Можно получить", "busy": "У сотрудника", "unavailable": "Получение недоступно"}.get(state, "")),
                ) if label
            ],
            "locations": location_page.object_list,
            "categories": Category.objects.order_by("name"),
            "places": Place.objects.only("pk", "name", "public_number").order_by("name"),
            "searched": bool(query or category or place or state),
            "query": query,
            "category": category,
            "place": place,
            "state": state,
        },
    )


@worker_only
@require_GET
def recent_items(request):
    ids = request.GET.get("ids", "").split(",")[:8]
    ids = list(dict.fromkeys(int(value) for value in ids if re.fullmatch(r"[1-9][0-9]{0,17}", value)))
    records = Item.objects.filter(pk__in=ids, archived=False).only("pk", "name", "public_number").in_bulk()
    response = JsonResponse([
        {"label": str(records[pk]), "url": reverse("item", args=[pk])}
        for pk in ids if pk in records
    ], safe=False)
    response["Cache-Control"] = "private, no-store"
    return response


@manager_only
@require_GET
def overview(request):
    available = Q(holder=None, place__isnull=False, technical=Item.Technical.READY, missing=False)
    counts = Item.objects.filter(archived=False).aggregate(
        total=Count("pk"),
        available=Count("pk", filter=available),
        busy=Count("pk", filter=Q(holder__isnull=False)),
    )
    counts["problems"] = Incident.objects.filter(resolution__isnull=True).count()
    employees = User.objects.exclude(status=User.Status.DELETED)
    counts["employees"] = employees.count()
    counts["waiting"] = employees.filter(status=User.Status.WAITING).count()
    return render(request, "inventory/overview.html", {
        "counts": counts,
        "recent_events": Event.objects.select_related("actor").order_by("-created_at", "-pk")[:8],
    })


@active_only
def mine(request):
    return render(
        request,
        "inventory/list.html",
        {
            "title": "Мои предметы",
            "items": items().filter(holder=request.user).order_by("name", "pk"),
        },
    )


@manager_only
def in_use(request):
    return render(
        request,
        "inventory/list.html",
        {
            "title": "Предметы в работе",
            "items": items()
            .filter(holder__isnull=False)
            .order_by("period__started_at", "pk"),
            "show_timer": True,
        },
    )


@manager_only
@require_GET
def journal(request):
    qs = Event.objects.select_related("actor").order_by("-created_at", "-pk")
    params = {k: request.GET.get(k, "").strip()[:200] for k in ("q", "actor", "item", "action", "start", "end")}
    if params["q"]:
        qs = qs.filter(Q(subject__icontains=params["q"]) | Q(reason__icontains=params["q"]) | Q(actor__full_name__icontains=params["q"]) | Q(actor__us__icontains=params["q"]))
    if params["actor"]:
        qs = qs.filter(Q(actor__us__icontains=params["actor"]) | Q(actor__full_name__icontains=params["actor"]) | Q(actor__username__icontains=params["actor"]))
    if params["item"]:
        number = public_number(params["item"])
        if number is not None:
            qs = qs.filter(Q(item__public_number=number) | Q(subject__icontains=f"{number:010d}"))
        else:
            qs = qs.filter(subject__icontains=params["item"])
    if params["action"]:
        qs = qs.filter(action=params["action"])
    for key, lookup in (("start", "created_at__date__gte"), ("end", "created_at__date__lte")):
        if params[key]:
            try:
                date = parse_date(params[key])
            except ValueError:
                date = None
            if date is None:
                return HttpResponseBadRequest("Неверная дата.")
            qs = qs.filter(**{lookup: date})
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="inventory-journal.csv"'
        response["Cache-Control"] = "private, no-store"
        response.write("\ufeff")
        writer = csv.writer(response, delimiter=";")
        def safe(value):
            text = str(value or "")
            return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")) else text
        writer.writerow([ui(x) for x in ("Дата", "Операция", "Предмет", "Сотрудник", "US", "Основание")])
        for event in qs.iterator(chunk_size=500):
            writer.writerow([safe(event.created_at.isoformat()), safe(ui(event.action)), safe(event.subject), safe(event.actor.full_name), safe(event.actor.us), safe(event.reason)])
        return response
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    return render(request, "inventory/journal.html", {"events": page.object_list, "page": page,
                  "filters": params, "params": urlencode(params), "actions": Event.objects.order_by("action").values_list("action", flat=True).distinct()})


@worker_only
def place_view(request, pk):
    place = get_object_or_404(Place.objects.select_related("kind"), pk=pk)
    context = {"place": place, "items": items().filter(place=place).order_by("name", "pk")}
    if request.user.can_manage:
        # Catalog events predating public numbers carry the legacy М-number.
        context["events"] = Event.objects.select_related("actor").filter(
            (Q(action__in=["Создание · Место", "Изменение · Место"])
             & (Q(subject__endswith=f" · М-{pk}") | Q(subject__endswith=f" · ID {place.printed_number}")))
            | Q(before__place=pk) | Q(after__place=pk)
        )
    return render(
        request,
        "inventory/place.html",
        context,
    )


def unpack(ticket, actor):
    try:
        data = signing.loads(ticket, salt="inventory-action")
    except signing.BadSignature:
        raise PermissionDenied("Недействительный шаг операции.")
    if data["actor"] != actor.pk:
        raise PermissionDenied
    return data


def pack(data):
    return signing.dumps(data, salt="inventory-action", compress=True)


def ticket_url(name, ticket, **kwargs):
    return reverse(name, kwargs=kwargs) + "?" + urlencode({"ticket": ticket})


def item_history(item, request):
    if not request.user.can_manage:
        return {}
    events = item.events.select_related("actor")
    history = request.GET.get("history", "all")
    if history == "incidents":
        kinds = [Incident.Kind.MISSING, Incident.Kind.FOUND, Incident.Kind.ARCHIVED]
        events = events.filter(
            Q(report__kind__in=kinds) | Q(resolved_incidents__kind__in=kinds)
        ).distinct()
    elif history == "technical":
        events = events.filter(
            arguments__action__in=["fault", "ready", "broken", "retire", "restore"]
        )
    return {"events": events, "history": history}


@active_only
def item_view(request, pk):
    obj = get_object_or_404(Item.objects.defer("photo"), pk=pk)
    ticket = request.GET.get("ticket", "")
    scanned = False
    if ticket:
        data = unpack(ticket, request.user)
        scanned = (
            data["step"] == "item"
            and data["item"] == pk
            and data["version"] == obj.version
        )
    if obj.archived:
        if not request.user.can_manage and not scanned:
            raise Http404
        return render(
            request,
            "inventory/archived_item.html",
            {
                "item": obj,
                "ticket": ticket,
                "scanned": scanned,
                **item_history(obj, request),
            },
        )
    if not request.user.can_work and not scanned and obj.holder_id != request.user.pk:
        raise PermissionDenied
    allowed = available_actions(obj, request.user)
    return render(
        request,
        "inventory/item.html",
        {
            "item": obj,
            "ticket": ticket,
            "scanned": scanned,
            "actions": [(a, ACTIONS[a]) for a in allowed],
            "reports": Incident.objects.filter(
                kind=Incident.Kind.FOUND,
                event__item=obj,
                event__actor=request.user,
                resolution=None,
                event__after__version=obj.version,
            ),
            "has_photo": Item.objects.filter(pk=pk, photo__isnull=False).exists(),
            **item_history(obj, request),
        },
    )


@worker_only
def picture(request, pk, entity="item"):
    records = Place.objects.all() if entity == "place" else Item.objects.filter(archived=False)
    photo = (
        records.filter(pk=pk)
        .values_list("photo", flat=True)
        .first()
    )
    if not photo:
        raise Http404
    return HttpResponse(bytes(photo), content_type="image/jpeg")


@worker_only
@require_GET
def thumbnail(request, pk):
    photo = Item.objects.filter(pk=pk, archived=False).values_list("photo", flat=True).first()
    if not photo:
        raise Http404
    digest = sha256(bytes(photo)).hexdigest()
    key = "item-thumb-v2:" + digest
    cached = cache.get(key)
    if cached is not None:
        return HttpResponse(cached, content_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
    try:
        with Image.open(BytesIO(bytes(photo))) as source:
            source.thumbnail((180, 180))
            output = BytesIO()
            source.convert("RGB").save(output, format="JPEG", quality=75)
    except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
        raise Http404
    cache.set(key, output.getvalue(), 3600)
    response = HttpResponse(output.getvalue(), content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    return response


@worker_only
def label(request, entity, pk, image=False):
    obj = get_object_or_404(items() if entity == "item" else Place, pk=pk)
    if not request.user.can_manage:
        raise PermissionDenied
    if image:
        return qr_svg("catalog", obj.printed_number)
    return render(
        request,
        "inventory/label.html",
        {
            "object": obj,
            "entity": entity,
            "code": f"ID {obj.printed_number}",
            "number": obj.printed_number,
            "type": "ПРЕДМЕТ" if entity == "item" else "МЕСТО",
            "src": reverse("label_svg_" + entity, args=[pk]),
        },
    )


def external(request, pk):
    return redirect("scanner")


def scanner_return(request, subject=None, expected=""):
    """Return only to a local, viewable page; never to a POST-only endpoint."""
    fallback = reverse("profile")
    if subject is not None:
        fallback = reverse("item", args=[subject.pk])
    elif re.fullmatch(r"[1-9][0-9]{0,17}", expected or ""):
        fallback = reverse("item", args=[expected])
    candidate = (request.POST.get("return_to", "") if request.method == "POST"
                 else request.META.get("HTTP_REFERER", ""))
    if not candidate or not url_has_allowed_host_and_scheme(
        candidate, {request.get_host()}, require_https=request.is_secure()
    ):
        return fallback
    try:
        parts = urlsplit(candidate)
        if not parts.path.startswith("/") or parts.path.startswith("//") or "\\" in parts.path:
            return fallback
        name = resolve(parts.path).url_name
    except (ValueError, Resolver404):
        return fallback
    allowed = {"profile", "mine", "item", "notices"}
    if request.user.can_work:
        allowed.update({"workspace", "place", "transfers", "transfer", "transfer_start"})
    if request.user.can_manage:
        allowed.update({"overview", "people", "account", "directory", "stocktakes", "stocktake",
                        "stocktake_summary", "in_use", "journal", "problems", "archive"})
    if name not in allowed:
        return fallback
    return parts.path + ("?" + parts.query if parts.query else "")


@login_required
@require_http_methods(["GET", "POST"])
def scanner(request):
    if request.user.status != User.Status.ACTIVE:
        return render(request, "restricted.html", status=403)
    ticket = (
        request.POST.get("ticket", "")
        if request.method == "POST"
        else request.GET.get("ticket", "")
    )
    context = {"ticket": ticket}
    data = unpack(ticket, request.user) if ticket else None
    if data:
        if data.get("step") != "destination":
            return HttpResponseBadRequest("Неверный шаг.")
        if request.user.finish_required and data["action"] != Action.RETURN:
            raise PermissionDenied
        context["subject"] = get_object_or_404(items(), pk=data["item"])
    expected = request.GET.get("item", "") or request.POST.get("expected", "")
    context["expected"] = expected
    # Show the intended object's name only if the existing working access allows it.
    # Never expose an archived item or another holder's item to a restricted account.
    if not data and re.fullmatch(r"[1-9][0-9]{0,17}", expected):
        candidates = Item.objects.filter(archived=False, pk=expected).only("name", "public_number")
        if not request.user.can_work:
            candidates = candidates.filter(holder=request.user)
        context["expected_item"] = candidates.first()
    context["return_to"] = scanner_return(request, context.get("subject"), expected)
    if request.method == "POST":
        result = parse_label(request.POST.get("code", ""))
        error = "Неизвестная метка или адрес другого приложения."
        if data:
            if result and result[0] == "place":
                destination = Place.objects.filter(pk=result[1]).first()
                if destination:
                    item = context["subject"]
                    if destination.is_zone and data["action"] != Action.ADMIN_RETURN:
                        error = "Выберите обычное место. Для зоны сдачи предусмотрено отдельное действие."
                    elif not item.permits(destination) and not request.user.can_manage:
                        error = "Это место запрещено правилами предмета. Сканируйте разрешённое место."
                    else:
                        data.update(step="confirm", place=destination.pk)
                        return redirect(ticket_url("confirmation", pack(data)))
            elif result:
                error = "Сейчас требуется метка места."
        elif result:
            entity, pk = result
            if expected and (entity != "item" or expected != str(pk)):
                error = "Отсканируйте метку выбранного предмета."
            elif entity == "item" and (
                obj := Item.objects.only("pk", "version").filter(pk=pk).first()
            ):
                scanned = pack(
                    {
                        "actor": request.user.pk,
                        "step": "item",
                        "item": pk,
                        "version": obj.version,
                    }
                )
                return redirect(ticket_url("item", scanned, pk=pk))
            elif (
                entity == "place"
                and request.user.can_work
                and Place.objects.filter(pk=pk).exists()
            ):
                return redirect("place", pk=pk)
            elif entity == "us":
                if not request.user.can_manage:
                    raise PermissionDenied
                if User.objects.filter(pk=pk).exists():
                    return redirect("account", pk=pk)
        context["error"] = error
    return render(request, "scanner.html", context)


@active_only
@require_POST
def scan_photo(request):
    try:
        code = read_qr(request.FILES.get("photo"))
    except ScanPhotoError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse({"code": code})


@active_only
@require_POST
def prepare(request, pk):
    item = get_object_or_404(items(), pk=pk)
    data = unpack(request.POST.get("ticket", ""), request.user)
    action = request.POST.get("action")
    if data["step"] != "item" or data["item"] != pk:
        raise PermissionDenied
    if data["version"] != item.version or action not in available_actions(
        item, request.user
    ):
        return conflict(
            request, item, "Состояние предмета изменилось. Отсканируйте метку повторно."
        )
    take = action == Action.TAKE
    data.update(
        action=action,
        place=None,
        key=str(uuid.uuid4()),
        step="confirm" if take else "destination",
    )
    return redirect(ticket_url("confirmation" if take else "scanner", pack(data)))


def conflict(request, item, message):
    return render(
        request,
        "inventory/conflict.html",
        {"item": item, "message": message},
        status=409,
    )


@active_only
@require_http_methods(["GET", "POST"])
def confirmation(request):
    ticket = request.GET.get("ticket", "")
    data = unpack(ticket, request.user)
    if data["step"] != "confirm":
        raise PermissionDenied
    item = get_object_or_404(items(), pk=data["item"])
    if request.method == "POST":
        try:
            event = record_movement(
                request.user.pk, data, request.POST.get("reason", "")
            )
        except Conflict as exc:
            return conflict(request, item, str(exc))
        return redirect("receipt", key=event.request_key)
    place = get_object_or_404(Place, pk=data["place"]) if data["place"] else None
    return render(
        request,
        "inventory/confirm.html",
        {
            "item": item,
            "place": place,
            "action": ACTIONS[data["action"]],
            "key": data["key"],
            "need_reason": data["action"] == Action.ADMIN_RETURN
            or (place and not item.permits(place)),
        },
    )


@active_only
@require_GET
def receipt(request, key):
    event = Event.objects.filter(actor=request.user, request_key=key).first()
    return render(
        request,
        "inventory/receipt.html",
        {"event": event, "key": key},
        status=200 if event else 404,
    )
