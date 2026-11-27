from hashlib import sha256
import json

from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from accounts.administration import manager_only
from .forms import BulkRulesForm, CategoryForm, ItemForm, PlaceForm
from .models import Category, Event, Item, Place, PlaceType
from .services import catalog_manager, category_ids, rule_snapshot


def set_rules(item, rules):
    item.unrestricted = rules["any"]
    item.catalog_revision += 1
    item.save()
    item.allowed_types.set(rules["types"])
    item.allowed_places.set(rules["places"])


def describe(obj):
    if obj is None:
        return {}
    if isinstance(obj, Category):
        return {"name": obj.name, "parent": obj.parent_id}
    if isinstance(obj, Place):
        return {
            "name": obj.name,
            "kind": obj.kind.name,
            "zone": obj.is_zone,
            "description": obj.description,
            "photo": sha256(bytes(obj.photo)).hexdigest() if obj.photo else None,
        }
    return {
        "name": obj.name,
        "kind": obj.kind,
        "category": obj.category_id,
        "description": obj.description,
        "rules": rule_snapshot(obj),
        "photo": sha256(bytes(obj.photo)).hexdigest() if obj.photo else None,
    }


@manager_only
def directory(request):
    return render(
        request,
        "inventory/directory.html",
        {
            "places": Place.objects.select_related("kind").defer("photo").order_by("name"),
            "categories": Category.objects.select_related("parent").order_by("name"),
        },
    )


FORMS = {
    "item": (Item, ItemForm, "Карточка предмета"),
    "place": (Place, PlaceForm, "Место"),
    "category": (Category, CategoryForm, "Категория"),
}


@manager_only
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit(request, entity, pk=None):
    model, form_type, title = FORMS[entity]
    actor = (
        catalog_manager(request.user.pk) if request.method == "POST" else request.user
    )
    obj = get_object_or_404(model, pk=pk) if pk else None
    before = describe(obj) if request.method == "POST" else {}
    form = form_type(
        request.POST if request.method == "POST" else None,
        request.FILES if request.method == "POST" else None,
        instance=obj,
    )
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        if entity == "place":
            obj.kind, _ = PlaceType.objects.get_or_create(
                name=form.cleaned_data["type_name"].strip()
            )
        if entity in ("item", "place"):
            if form.cleaned_data.get("remove_photo"):
                obj.photo = None
            if form.cleaned_data["picture"]:
                obj.photo = form.cleaned_data["picture"]
        if entity == "item":
            set_rules(obj, form.rules())
        else:
            obj.save()
        verb = "Изменение" if pk else "Создание"
        Event.objects.create(
            actor=actor,
            subject=str(obj),
            item=obj if entity == "item" else None,
            action=f"{verb} · {title}",
            before=before,
            after=describe(obj),
        )
        messages.success(request, "Сохранено.")
        if entity in ("item", "place"):
            return redirect(entity, pk=obj.pk)
        return redirect("directory")
    return render(request, "inventory/edit.html", {
        "form": form, "title": title, "object": obj, "entity": entity,
        "photo_object": obj if entity in ("item", "place") else None,
        "place_types": PlaceType.objects.order_by("name") if entity == "place" else (),
    })


@manager_only
@require_http_methods(["GET", "POST"])
@transaction.atomic
def bulk_rules(request):
    actor = (
        catalog_manager(request.user.pk) if request.method == "POST" else request.user
    )
    form = BulkRulesForm(request.POST or None)
    context = {"form": form}
    if request.method == "POST" and form.is_valid():
        category = form.cleaned_data["category"].pk
        descend = form.cleaned_data["descend"]
        rules = form.rules()
        items = list(
            Item.objects.filter(
                category_id__in=category_ids(category, descend), archived=False
            )
            .defer("photo")
            .order_by("pk")
        )
        # Bind the confirmation to exactly the membership, revisions and rules reviewed.
        data = [category, descend, rules, [(i.pk, i.catalog_revision) for i in items]]
        signature = signing.Signer(salt="catalog-preview").signature(json.dumps(data))
        previous = request.POST.get("preview")
        if previous == signature:
            for item in items:
                before = rule_snapshot(item)
                set_rules(item, rules)
                Event.objects.create(
                    actor=actor,
                    subject=str(item),
                    item=item,
                    action="Замена правил категории",
                    before=before,
                    after=rules,
                )
            messages.success(request, f"Правила обновлены у {len(items)} предметов.")
            return redirect("directory")
        if previous:
            messages.warning(
                request, "Выбор или карточки изменились. Проверьте список ещё раз."
            )
        context.update(items=items, preview=signature)
    return render(request, "inventory/bulk.html", context)
