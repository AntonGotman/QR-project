from uuid import uuid4

import qrcode
from django.db import IntegrityError, transaction
from django.db.models import F
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe
from qrcode.image.svg import SvgPathImage

from accounts.access import administrator_required
from identifiers.models import NumberUnavailable
from movements.commands import MovementConflict
from movements.placement import place_instance_for_first_time

from .addresses import PlaceTree
from .forms import InitialPlacementForm, InspectionDeskForm, InstanceForm, PlaceForm
from .labels import ITEM, PLACE, label_value
from .models import INSPECTION_DESK_NAME, Instance, Place
from .photos import apply_photo
from .views import get_place, render_catalog, render_instance_card, render_place_register, search_navigation

LABEL_MODELS = {ITEM: Instance, PLACE: Place}


@administrator_required
@require_safe
def catalog(request):
    return render_catalog(request, administrator=True)


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
def create_place(request):
    return create_record(request, PlaceForm, "Новое место", "catalog_place")


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
def create_instance(request):
    return create_record(request, InstanceForm, "Добавить предмет", "catalog_instance")


@administrator_required
@require_safe
def inspection_desk(request):
    desk = Place.objects.annotate(photo_id=F("photo__pk")).filter(inspection_desk=True).first()
    if desk is None:
        return render(request, "catalog/empty_desk.html")
    return render_place_register(request, desk, administrator=True, desk_workspace=True)


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
def register_inspection_desk(request):
    if request.method != "POST" or Place.objects.filter(inspection_desk=True).exists():
        return redirect("inspection_desk")
    try:
        return create_record(
            request, InspectionDeskForm, INSPECTION_DESK_NAME, "inspection_desk",
            draft=Place(name=INSPECTION_DESK_NAME, inspection_desk=True),
        )
    except IntegrityError:
        desk = Place.objects.filter(inspection_desk=True).first()
        if desk is None:
            raise
        return redirect("inspection_desk")


def create_record(request, form_class, title, detail_route, *, draft=None):
    navigation = search_navigation(request, True)
    form = form_class(request.POST if request.method == "POST" else None, request.FILES or None, instance=draft)
    if request.method == "POST" and form.is_valid():
        record = form.save(commit=False)
        if isinstance(record, Instance):
            record.position = Instance.Position.AWAITING_PLACEMENT
        try:
            with transaction.atomic():
                record.save()
                apply_photo(form)
        except NumberUnavailable as error:
            form.add_error(None, str(error))
        else:
            if detail_route == "inspection_desk":
                return redirect(detail_route)
            return redirect(reverse(detail_route, args=[record.number], query=request.GET))
    return render(request, "catalog/edit.html", {
        "title": title, "form": form, "submit": "Создать", **navigation,
        "cancel_url": reverse("inspection_desk") if draft else navigation.get("catalog_url"),
    })


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_instance(request, number):
    return edit_record(request, number, InstanceForm, "Редактирование предмета", "catalog_instance")


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit_place(request, number):
    return edit_record(request, number, PlaceForm, "Редактирование места", "catalog_place")


@transaction.atomic
def edit_record(request, number, form_class, title, detail_route):
    records = form_class.Meta.model.objects.annotate(photo_id=F("photo__pk"))
    options = {}
    if form_class is PlaceForm:
        # Always lock in the same order, before locking either end of a move.
        options["tree"] = PlaceTree(lock=request.method == "POST")
        records = records.filter(inspection_desk__isnull=True)
    if request.method == "POST":
        records = records.select_for_update()
    record = get_object_or_404(records, number=number)
    navigation = search_navigation(request, True)
    card_url = reverse(detail_route, args=[number], query=request.GET)
    form = form_class(request.POST if request.method == "POST" else None, request.FILES or None, instance=record, **options)
    move = None
    status = 200
    if form.is_valid():
        if form.cleaned_data["version"] != record.description_version:
            form.add_error(None, "Карточку уже изменили. Скопируйте свои правки и откройте её заново.")
            status = 409
        else:
            if form_class is PlaceForm and form.initial["parent"] != record.parent_id:
                move = options["tree"].move_preview(record)
            if request.headers.get("X-Place-Preview"):
                if not move:
                    return HttpResponse(status=204)
                return render(request, "catalog/place_move.html", {"move": move})
            if not move or form.cleaned_data["confirm_move"] == move["signature"]:
                save_description(form, request.user)
                return redirect(card_url)
            form.data = form.data.copy()
            form.data["confirm_move"] = move["signature"]
    return render(request, "catalog/edit.html", {
        "title": title, "form": form, "submit": "Сохранить",
        "move": move, "number": number, "cancel_url": card_url, **navigation,
    }, status=status)


def save_description(form, actor):
    record = form.instance
    changes = []
    fields = []
    for name in form.Meta.fields:
        field = form.fields[name]
        before = form.initial[name]
        after = form.cleaned_data[name]
        if name == "parent":
            if before == record.parent_id:
                continue
            before = field.tree.label(field.tree.places[before]) if before else field.empty_label
            after = field.tree.label(after) if after else field.empty_label
        elif name == "category":
            if before == record.category_id:
                continue
            before = str(field.queryset.get(pk=before)) if before else "Без категории"
            after = str(after) if after else "Без категории"
        elif before == after:
            continue
        choices = dict(field.choices) if name == "icon" else {}
        fields.append(name)
        changes.append({
            "field": field.label, "before": choices.get(before, before), "after": choices.get(after, after),
        })
    photo_change = apply_photo(form)
    if photo_change:
        changes.append(photo_change)
    if not changes:
        return
    record.description_version += 1
    record.save(update_fields=[*fields, "description_version"])
    record.edits.create(actor=actor, changes=changes)


@administrator_required
@require_safe
def catalog_instance(request, number):
    return render_instance_card(request, number, administrator=True)


@administrator_required
@require_safe
def catalog_place(request, number):
    return render_place_register(request, get_place(number), administrator=True)


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
def initial_placement(request, number):
    instance = get_object_or_404(Instance, number=number)
    if request.method != "POST" and instance.position != Instance.Position.AWAITING_PLACEMENT:
        return redirect("catalog_instance", number=number)

    form = InitialPlacementForm(request.POST if request.method == "POST" else None, initial={"key": uuid4()})
    status = 200
    if request.method == "POST" and form.is_valid():
        try:
            place_instance_for_first_time(
                actor_id=request.user.pk, number=number,
                place_number=form.cleaned_data["place"].number, key=form.cleaned_data["key"],
            )
        except MovementConflict as error:
            form.add_error(None, str(error))
            status = 409
        else:
            return redirect("catalog_instance", number=number)
    return render(request, "catalog/edit.html", {
        "title": "Первичное размещение", "instance": instance, "form": form, "submit": "Разместить",
    }, status=status)


@administrator_required
@require_safe
def print_label(request, kind, number):
    record = get_object_or_404(LABEL_MODELS[kind], number=number)
    return render(request, "catalog/label.html", {"record": record, **paper_label(kind, record.number)})


@administrator_required
@require_safe
def label_png(request, kind, number):
    record = get_object_or_404(LABEL_MODELS[kind], number=number)
    response = HttpResponse(content_type="image/png")
    qrcode.make(label_value(kind, record.number)).save(response, format="PNG")
    return response


@administrator_required
@require_safe
def label_svg(request, kind, number):
    record = get_object_or_404(LABEL_MODELS[kind], number=number)
    response = render(
        request, "catalog/paper_label.svg", paper_label(kind, record.number), content_type="image/svg+xml",
    )
    response["Content-Disposition"] = f'attachment; filename="{kind}-{number}.svg"'
    return response


def paper_label(kind, number):
    qr = qrcode.make(label_value(kind, number), image_factory=SvgPathImage)
    return {
        "kind": kind,
        "number": number,
        "qr_path": qr.path.get("d"),
        "qr_size": qr.units(qr.pixel_size, text=False),
    }
