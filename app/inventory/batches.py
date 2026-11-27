import uuid
from io import BytesIO
from zipfile import ZipFile

from django import forms
from django.core import signing
from django.db import transaction
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from accounts.administration import manager_only
from .catalog import describe, set_rules
from .forms import ItemForm
from .models import Category, Event, Item
from .services import catalog_manager

LIMIT = 100
ACTION = "Создание · Карточка предмета"


class BatchForm(ItemForm):
    quantity = forms.IntegerField(label="Количество экземпляров", min_value=1, max_value=LIMIT, initial=1)


class ImportForm(forms.Form):
    file = forms.FileField(label="Файл Excel", widget=forms.FileInput(attrs={"accept": ".xlsx"}))


def token(request):
    return signing.dumps({"actor": request.user.pk, "key": str(uuid.uuid4())}, salt="batch-create")


def get_key(request):
    try:
        data = signing.loads(request.POST.get("batch_token", ""), salt="batch-create", max_age=3600)
        if data["actor"] == request.user.pk:
            return uuid.UUID(data["key"])
    except (signing.BadSignature, KeyError, ValueError, TypeError):
        pass
    return None


def existing(actor, key):
    return Event.objects.filter(actor=actor, request_key=key, arguments__batch=True).first()


def create_records(actor, key, entries):
    ids = []
    first = None
    for data, rules, quantity in entries:
        for _ in range(quantity):
            item = Item(**data)
            set_rules(item, rules)
            event = Event.objects.create(actor=actor, item=item, subject=str(item), action=ACTION,
                after=describe(item), request_key=key if first is None else None,
                arguments={"batch": True, "batch_key": str(key)})
            if first is None:
                first = event
            ids.append(item.pk)
    first.arguments["ids"] = ids
    first.save(update_fields=["arguments"])


@manager_only
@require_http_methods(["GET", "POST"])
@transaction.atomic
def create(request):
    source = None
    initial = {"mode": "any"}
    if request.GET.get("copy"):
        copy_id = request.GET["copy"]
        if not copy_id.isascii() or not copy_id.isdigit() or len(copy_id) > 18:
            raise Http404
        source = get_object_or_404(Item, pk=copy_id, archived=False)
        initial.update(name=source.name, kind=source.kind, category=source.category_id, description=source.description,
                       mode="any" if source.unrestricted else "selected",
                       types=list(source.allowed_types.values_list("pk", flat=True)),
                       places=list(source.allowed_places.values_list("pk", flat=True)))
    form = BatchForm(request.POST if request.method == "POST" else None,
                     request.FILES if request.method == "POST" else None, initial=initial)
    if source and source.photo:
        form.fields["remove_photo"] = forms.BooleanField(label="Не копировать фотографию", required=False)
    if request.method == "POST":
        key = get_key(request)
        if not key:
            return HttpResponseBadRequest("Обновите страницу и повторите.")
        actor = catalog_manager(request.user.pk)
        if existing(actor, key):
            return redirect("batch_labels", key=key)
        if form.is_valid():
            data = {k: form.cleaned_data[k] for k in ("name", "kind", "category", "description")}
            inherited_photo = source.photo if source and not form.cleaned_data.get("remove_photo") else None
            data["photo"] = form.cleaned_data["picture"] or inherited_photo
            create_records(actor, key, [(data, form.rules(), form.cleaned_data["quantity"])])
            return redirect("batch_labels", key=key)
    return render(request, "inventory/batch_create.html", {"form": form, "batch_token": token(request), "source": source, "photo_object": source, "entity": "item", "batch": True})


def read_import(file):
    from openpyxl import load_workbook
    if file.size > 2 * 1024 * 1024:
        raise forms.ValidationError("Файл Excel больше 2 МБ.")
    raw = file.read()
    try:
        with ZipFile(BytesIO(raw)) as archive:
            if len(archive.infolist()) > 1000 or sum(z.file_size for z in archive.infolist()) > 16 * 1024 * 1024:
                raise ValueError("size")
        book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    except Exception as exc:
        raise forms.ValidationError("Не удалось прочитать XLSX.") from exc
    entries = []
    total = 0
    try:
        rows = book.active.iter_rows(max_col=5, values_only=False)
        header = next(rows, ())
        if [str(c.value or "").strip().lower() for c in header] != ["name", "quantity", "kind", "category", "description"]:
            raise forms.ValidationError("Используйте заголовки name, quantity, kind, category, description.")
        for line, cells in enumerate(rows, 2):
            if line > LIMIT + 1:
                raise forms.ValidationError("Не более 100 строк и экземпляров за импорт.")
            if any(c.data_type == "f" for c in cells):
                raise forms.ValidationError("Формулы в файле не поддерживаются.")
            name, quantity, kind, category, description = [c.value for c in cells]
            if all(x is None for x in (name, quantity, kind, category, description)):
                continue
            name, kind, description = str(name or "").strip(), str(kind or "single").strip(), str(description or "")
            if not name or len(name) > 150 or kind not in ("single", "kit") or len(description) > 5000:
                raise forms.ValidationError("Проверьте название, вид и описание.")
            if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= LIMIT:
                raise forms.ValidationError("Количество должно быть целым числом от 1 до 100.")
            total += quantity
            if total > LIMIT:
                raise forms.ValidationError("Не более 100 строк и экземпляров за импорт.")
            category_obj = None
            if category is not None and str(category).strip():
                matches = Category.objects.filter(name=str(category).strip())[:2]
                if len(matches) != 1:
                    raise forms.ValidationError("Категория не найдена или неоднозначна.")
                category_obj = matches[0]
            entries.append(({"name": name, "kind": kind, "category": category_obj, "description": description},
                            {"any": True, "types": [], "places": []}, quantity))
    except forms.ValidationError:
        raise
    except Exception as exc:
        raise forms.ValidationError("Не удалось прочитать XLSX.") from exc
    finally:
        book.close()
    if not entries:
        raise forms.ValidationError("Файл не содержит предметов.")
    return entries


@manager_only
@require_http_methods(["GET", "POST"])
@transaction.atomic
def import_items(request):
    form = ImportForm(request.POST if request.method == "POST" else None, request.FILES if request.method == "POST" else None)
    if request.GET.get("template") == "1":
        from openpyxl import Workbook
        book = Workbook()
        book.active.append(["name", "quantity", "kind", "category", "description"])
        book.active.append(["Example", 1, "single", "", ""])
        buffer = BytesIO()
        book.save(buffer)
        response = HttpResponse(buffer.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = 'attachment; filename="inventory-import.xlsx"'
        return response
    if request.method == "POST":
        key = get_key(request)
        if not key:
            return HttpResponseBadRequest("Обновите страницу и повторите.")
        actor = catalog_manager(request.user.pk)
        if existing(actor, key):
            return redirect("batch_labels", key=key)
        if form.is_valid():
            try:
                entries = read_import(form.cleaned_data["file"])
            except forms.ValidationError as exc:
                form.add_error("file", exc)
            else:
                create_records(actor, key, entries)
                return redirect("batch_labels", key=key)
    return render(request, "inventory/batch_import.html", {"form": form, "batch_token": token(request)})


@manager_only
@require_GET
def print_batch(request, key):
    event = existing(request.user, key)
    if not event:
        raise Http404
    ids = event.arguments["ids"]
    items = Item.objects.filter(pk__in=ids, archived=False).only("pk", "name", "public_number").order_by("pk")
    labels = [{"object": obj, "entity": "item", "number": obj.printed_number,
               "type": "ПРЕДМЕТ", "code": "ID " + obj.printed_number,
               "src": reverse("label_svg_item", args=[obj.pk])} for obj in items]
    return render(request, "inventory/batch_labels.html", {"labels": labels})
