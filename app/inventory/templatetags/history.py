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
