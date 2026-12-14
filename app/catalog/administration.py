from uuid import uuid4

import qrcode
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe
from qrcode.image.svg import SvgPathImage

from accounts.access import administrator_required
from movements.commands import MovementConflict
from movements.placement import place_instance_for_first_time

from .forms import InitialPlacementForm, InspectionDeskForm, InstanceForm, PlaceForm
from .labels import ITEM, PLACE, label_value
from .models import INSPECTION_DESK_NAME, Instance, Place
from .views import render_catalog, render_instance_card, render_place_register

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
@require_http_methods(["GET", "HEAD", "POST"])
def register_inspection_desk(request):
    desk = Place.objects.filter(inspection_desk=True).first()
    if desk is not None:
        return redirect("catalog_place", number=desk.number)
    try:
        return create_record(
            request, InspectionDeskForm, INSPECTION_DESK_NAME, "catalog_place",
            draft=Place(name=INSPECTION_DESK_NAME, inspection_desk=True),
        )
    except IntegrityError:
        desk = Place.objects.filter(inspection_desk=True).first()
        if desk is None:
            raise
        return redirect("catalog_place", number=desk.number)


def create_record(request, form_class, title, detail_route, *, draft=None):
    form = form_class(request.POST if request.method == "POST" else None, instance=draft)
    if request.method == "POST" and form.is_valid():
        record = form.save(commit=False)
        if isinstance(record, Instance):
            record.position = Instance.Position.AWAITING_PLACEMENT
        try:
            with transaction.atomic():
                record.save()
        except IntegrityError:
            if not form_class.Meta.model.objects.filter(number=record.number).exists():
                raise
            form.add_error("number", "Этот номер уже используется.")
        else:
            return redirect(detail_route, number=record.number)
    return render(request, "catalog/edit.html", {"title": title, "form": form, "submit": "Создать"})


@administrator_required
@require_safe
def catalog_instance(request, number):
    return render_instance_card(request, number, administrator=True)


@administrator_required
@require_safe
def catalog_place(request, number):
    return render_place_register(request, number, administrator=True)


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
