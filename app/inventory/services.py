from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from .models import CatalogClock, Category, Event, Item, Place, UsePeriod


class Conflict(Exception):
    """The requested transition no longer applies to the current state."""


class Action:
    PLACE = "place"
    MOVE = "move"
    TAKE = "take"
    RETURN = "return"
    ADMIN_RETURN = "admin_return"


ACTIONS = {
    Action.PLACE: "Разместить",
    Action.MOVE: "Переместить",
    Action.TAKE: "Получить",
    Action.RETURN: "Вернуть",
    Action.ADMIN_RETURN: "Оформить административный возврат",
}


def lock_catalog():
    clock, _ = CatalogClock.objects.select_for_update().get_or_create(pk=1)
    return clock


def catalog_manager(pk):
    lock_catalog()
    actor = User.objects.select_for_update().get(pk=pk)
    if not actor.can_manage:
        raise PermissionDenied
    return actor


def available_actions(item, user):
    if item.archived or user.status != User.Status.ACTIVE:
        return []
    if user.finish_required:
        return [Action.RETURN] if item.holder_id == user.pk else []
    if item.holder_id:
        if item.holder_id == user.pk:
            return [Action.RETURN]
        if user.can_manage and item.holder.status == User.Status.BLOCKED:
            return [Action.ADMIN_RETURN]
        return []
    if not item.place_id:
        return [Action.PLACE]
    if item.technical == Item.Technical.READY and not item.missing:
        return [Action.TAKE, Action.MOVE]
    return []


def position_snapshot(item):
    return {
        "label": item.position,
        "place": item.place_id,
        "holder": item.holder_id,
        "version": item.version,
    }


@transaction.atomic
def record_movement(actor_id, command, reason=""):
    clock = lock_catalog()
    actor = User.objects.select_for_update().get(pk=actor_id)
    if actor.status != User.Status.ACTIVE or (
        actor.finish_required and command["action"] != Action.RETURN
    ):
        raise PermissionDenied
    reason = reason.strip()
    arguments = {name: command[name] for name in ("action", "item", "version", "place")}
    arguments["reason"] = reason
    previous = Event.objects.filter(actor=actor, request_key=command["key"]).first()
    if previous:
        if previous.arguments != arguments:
            raise Conflict("Этот номер операции уже использован с другими параметрами.")
        return previous

    item = Item.objects.select_for_update().filter(pk=command["item"]).first()
    if item is None:
        raise Conflict("Предмет удалён. Обновите каталог.")
    if item.holder_id and item.holder_id != actor.pk:
        item.holder = User.objects.select_for_update().get(pk=item.holder_id)
    action = command["action"]
    if item.version != command["version"] or action not in available_actions(
        item, actor
    ):
        raise Conflict(
            "Состояние предмета или права изменились. Откройте актуальную карточку."
        )
    target = Place.objects.get(pk=command["place"]) if command["place"] else None
    if action == Action.TAKE:
        if target:
            raise Conflict("Для получения место назначения не указывается.")
    else:
        if not target:
            raise Conflict("Отсканируйте место назначения.")
        if target.is_zone and action != Action.ADMIN_RETURN:
            raise Conflict("Для обычного размещения выберите место вне зоны сдачи.")
        if not target.is_zone and not item.permits(target) and not actor.can_manage:
            raise Conflict("Размещение в этом месте запрещено правилами предмета.")
        if (action == Action.ADMIN_RETURN or not item.permits(target)) and not reason:
            raise Conflict("Укажите причину административного действия.")
    if len(reason) > 240:
        raise Conflict("Причина должна занимать до 240 символов.")

    from .transfers import cancel_for_items

    cancel_for_items([item.pk], "Положение предмета изменилось.")
    before = position_snapshot(item)
    period = item.period
    now = timezone.now()
    if action == Action.TAKE:
        period = UsePeriod.objects.create(item=item, source=item.place, started_at=now)
        item.holder, item.period = actor, period
    elif period:
        period.ended_at = now
        period.save(update_fields=["ended_at"])
        item.holder = item.period = None
    item.place = target
    item.version += 1
    item.save(update_fields=["holder", "period", "place", "version"])
    clock.sequence += 1
    clock.save(update_fields=["sequence"])
    return Event.objects.create(
        actor=actor,
        item=item,
        subject=str(item),
        action=ACTIONS[action],
        before=before,
        after=position_snapshot(item),
        period=period,
        arguments=arguments,
        sequence=clock.sequence,
        request_key=command["key"],
        reason=reason,
        created_at=now,
    )


def category_ids(root, descend):
    ids = {root}
    if descend:
        parents = {}
        for pk, parent in Category.objects.values_list("pk", "parent_id"):
            parents.setdefault(parent, []).append(pk)
        pending = [root]
        while pending:
            children = set(parents.get(pending.pop(), [])) - ids
            ids.update(children)
            pending.extend(children)
    return ids


def rule_snapshot(item):
    return {
        "any": item.unrestricted,
        "types": sorted(item.allowed_types.values_list("pk", flat=True)),
        "places": sorted(item.allowed_places.values_list("pk", flat=True)),
    }
