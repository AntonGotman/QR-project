import re

from accounts.models import User
from django.conf import settings
from django.urls import reverse
from django.utils.html import format_html
from django import template

register = template.Library()

LABELS = {
    "name": "Название", "parent": "Родительская категория", "category": "Категория",
    "kind": "Тип", "zone": "Админ-зона", "description": "Описание", "rules": "Размещение",
    "photo": "Фото", "any": "Любое обычное место", "places": "Разрешённые места",
    "types": "Разрешённые типы", "label": "Место или держатель",
    "technical_label": "Техническое состояние", "missing": "Отмечено отсутствие",
    "archived": "Списан",
}


def display(key, value):
    if value is None or value == "":
        return "—"
    if key == "photo":
        return "Сохранено"
    if key == "kind":
        return {"single": "Экземпляр", "kit": "Комплект"}.get(value, value)
    if key == "rules":
        if value["any"]:
            return "Любое обычное место"
        return " · ".join(f"{LABELS[k]}: {display(k, value[k])}" for k in ("types", "places"))
    if isinstance(value, bool):
        return "Да" if value else "Нет"
    if isinstance(value, list):
        return ", ".join(map(str, value)) or "—"
    return value


@register.filter
def changes(event):
    rows = []
    for key, label in LABELS.items():
        old, new = event.before.get(key), event.after.get(key)
        if old != new:
            after = "Заменено" if key == "photo" and old and new else display(key, new)
            rows.append((label, display(key, old), after))
    return rows


@register.filter
def historical_employee(value):
    """Render current US labels and archived labels that ended in the database key."""
    match = re.fullmatch(r"(В работе у )?(?:.* · US ([0-9]+)|US ([0-9]{8}))", str(value))
    if not match:
        return value
    number = match[3]
    if number is None:
        number = User.objects.filter(pk=match[2]).values_list("us", flat=True).first()
    if number is None:
        return "Сотрудник не найден"
    href = settings.PUBLIC_ORIGIN + reverse("employee_status", args=[number])
    return format_html('{}<a href="{}">US {}</a>', match[1] or "", href, number)
