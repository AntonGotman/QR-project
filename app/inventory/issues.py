"""Record observations separately from custody, technical decisions and archive entries."""

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from .models import Event, Incident, Item, Notice, Place, UsePeriod
from .services import Conflict, lock_catalog, position_snapshot
from .transfers import cancel_for_items, cancel_for_user

MISSING, FOUND, FAULT, ARCHIVED = Incident.Kind.values
ACTIONS = {
    MISSING: "Сообщить об отсутствии",
    FOUND: "Сообщить о находке",
    ARCHIVED: "Сообщить о находке в архиве",
    "place_found": "Разместить найденный предмет",
    "zone_found": "Сдать находку в зону",
    "take_found": "Получить с фиксацией находки",
    FAULT: "Сдать на техническую проверку",
    "ready": "Разрешить использование",
    "broken": "Признать неисправным",
    "retire": "Списать предмет",
    "restore": "Восстановить из архива",
}
OBSERVATIONS = (MISSING, FOUND, ARCHIVED)
MOVES = ("place_found", "zone_found", "take_found", FAULT, "retire", "restore")
MANAGEMENT = ("ready", "broken", "retire", "restore")


def state(item):
    return {
        **position_snapshot(item),
        "missing": item.missing,
        "technical": item.technical,
        "technical_label": item.get_technical_display(),
        "archived": item.archived,
    }


def notify(actor, recipients, event, text):
    Notice.objects.bulk_create(
        [
            Notice(
                sender=actor,
                recipient_id=pk,
                kind=Notice.Kind.SYSTEM,
                text=text,
                event=event,
            )
            for pk in set(recipients)
        ]
    )


def followups(issue, item, actor):
    if not issue or issue.resolution_id or issue.kind != FOUND or item.archived:
        return []
    if issue.event.actor_id != actor.pk or issue.event.after["version"] != item.version:
        return []
    actions = ["zone_found", FAULT]
    if item.technical == Item.Technical.READY:
        if actor.can_work or (item.holder_id and item.holder_id != actor.pk):
            actions.append("place_found")
        if actor.can_work and item.missing and item.place_id and not item.holder_id:
            actions.append("take_found")
    return actions


@transaction.atomic
def apply_issue(actor_id, data):
    clock = lock_catalog()
    actor = User.objects.select_for_update().get(pk=actor_id)
    if actor.status != User.Status.ACTIVE:
        raise PermissionDenied
    action = data["action"]
    if action in MANAGEMENT and not actor.can_manage:
        raise PermissionDenied
    previous = Event.objects.filter(actor=actor, request_key=data["key"]).first()
    if previous:
        if previous.arguments != data:
            raise Conflict("Параметры этой операции изменились.")
        return previous
    item = Item.objects.select_for_update().filter(pk=data["item"]).first()
    if item is None:
        raise Conflict("Предмет удалён. Обновите каталог.")
    if item.version != data["version"] or item.technical != data["health"]:
        raise Conflict("Состояние изменилось. Сверьтесь с карточкой.")
    if item.archived != (action in (ARCHIVED, "restore")):
        raise Conflict("Изменился статус архивной карточки.")
    note = data.get("note", "").strip()
    if len(note) > 240:
        raise Conflict("Примечание должно занимать до 240 символов.")
    place = Place.objects.filter(pk=data.get("place")).first()
    source = None
    if data.get("issue"):
        source = (
            Incident.objects.select_related("event")
            .filter(pk=data["issue"], event__item=item)
            .first()
        )
        if action not in followups(source, item, actor):
            raise Conflict("Сначала зарегистрируйте актуальную находку.")
    elif action in ("zone_found", "place_found", "take_found") or (
        action == FAULT and item.holder_id not in (None, actor.pk)
    ):
        raise Conflict("Сначала зарегистрируйте находку предмета.")
    before = state(item)
    period = item.period
    now = timezone.now()
    if action == MISSING:
        if (
            not actor.can_work
            or not item.place_id
            or data.get("place") != item.place_id
        ):
            raise Conflict(
                "Отсутствие можно отметить для текущего зарегистрированного места."
            )
        if item.missing:
            existing = (
                Incident.objects.select_related("event")
                .filter(event__item=item, kind=MISSING, resolution=None)
                .first()
            )
            if existing:
                return existing.event
        item.missing = True
    elif action in (FOUND, ARCHIVED):
        if action == FOUND and (
            data.get("finding") not in ("unattended", "wrong_place")
            or (data["finding"] == "wrong_place" and data.get("observation") != "place")
        ):
            raise Conflict("Укажите вид находки и место обнаружения.")
        if (
            item.holder_id
            and item.holder_id != actor.pk
            and action == FOUND
            and data["finding"] != "unattended"
        ):
            raise Conflict(
                "Для чужого закрепления требуется находка без держателя рядом."
            )
        if data.get("observation") not in ("outside", "place") or (
            data["observation"] == "place"
        ) != bool(place):
            raise Conflict("Укажите место обнаружения.")
    elif action == "take_found":
        if not actor.can_work:
            raise PermissionDenied
        period = UsePeriod.objects.create(item=item, source=item.place, started_at=now)
        item.place, item.holder, item.period = None, actor, period
        item.missing = False
    elif action in ("zone_found", "place_found", FAULT):
        if not place or place.is_zone != (action in ("zone_found", FAULT)):
            raise Conflict("Проверьте тип места назначения.")
        if (
            action == "place_found"
            and not item.permits(place)
            and not (actor.can_manage and note)
        ):
            raise Conflict(
                "Выберите разрешённое место либо оформите административное размещение с причиной."
            )
        if period:
            period.ended_at = now
            period.save(update_fields=["ended_at"])
        item.place, item.holder, item.period = place, None, None
        item.missing = False
        if action == FAULT:
            if item.technical != Item.Technical.READY:
                raise Conflict("Для предмета уже действует технический запрет.")
            item.technical = Item.Technical.CHECK
    elif action in ("ready", "broken"):
        if (
            not note
            or item.technical == Item.Technical.READY
            or (action == "broken" and item.technical != Item.Technical.CHECK)
        ):
            raise Conflict("Проверьте состояние и укажите основание решения.")
        item.technical = (
            Item.Technical.READY if action == "ready" else Item.Technical.BROKEN
        )
    elif action == "retire":
        basis = data.get("basis")
        permitted = (basis == "loss" and (item.missing or item.holder_id)) or (
            basis == "repair" and item.technical == Item.Technical.BROKEN
        )
        if not note or not permitted:
            raise Conflict(
                "Нужно подтвердить утрату после поиска или невозможность ремонта."
            )
        if period:
            period.ended_at = now
            period.save(update_fields=["ended_at"])
        item.holder = item.period = None
        item.archived = True
    elif action == "restore":
        if not place or not note or data.get("condition") not in Item.Technical.values:
            raise Conflict(
                "Подтвердите место приёма, техническое состояние и основание."
            )
        item.archived, item.place, item.technical, item.missing = (
            False,
            place,
            data["condition"],
            False,
        )
    else:
        raise Conflict("Неизвестное действие.")
    sequence = None
    if action in MOVES:
        item.version += 1
        clock.sequence += 1
        clock.save(update_fields=["sequence"])
        sequence = clock.sequence
        cancel_for_items([item.pk], "Изменилось положение предмета.")
    item.save(
        update_fields=[
            "archived",
            "missing",
            "technical",
            "place",
            "holder",
            "period",
            "version",
        ]
    )
    event = Event.objects.create(
        actor=actor,
        item=item,
        subject=str(item),
        action=ACTIONS[action],
        before=before,
        after=state(item),
        reason=note,
        request_key=data["key"],
        arguments=data,
        period=period,
        sequence=sequence,
    )
    if action in OBSERVATIONS or action == FAULT:
        Incident.objects.create(kind=action, event=event, observed_place=place)
    if source:
        source.resolution = event
        source.save(update_fields=["resolution"])
    if before["missing"] and not item.missing:
        Incident.objects.filter(kind=MISSING, event__item=item, resolution=None).update(
            resolution=event
        )
    if action in ("ready", "broken", "restore", "retire"):
        kinds = [ARCHIVED, FAULT, MISSING] if action == "restore" else [FAULT]
        Incident.objects.filter(
            kind__in=kinds, event__item=item, resolution=None
        ).update(resolution=event)
    recipients = set()
    if action in (*OBSERVATIONS, FAULT, "zone_found"):
        recipients.update(
            User.objects.filter(is_staff=True, status=User.Status.ACTIVE).values_list(
                "pk", flat=True
            )
        )
    if before["holder"] and before["holder"] != item.holder_id:
        recipients.add(before["holder"])
    notify(actor, recipients, event, f"{event.action} · {item}")
    return event


@transaction.atomic
def send_notice(actor_id, target_id, kind, text, key):
    lock_catalog()
    users = {
        u.pk: u
        for u in User.objects.select_for_update()
        .filter(pk__in=[actor_id, target_id])
        .order_by("pk")
    }
    actor, target = users[actor_id], users[target_id]
    if not actor.can_manage or kind not in (
        Notice.Kind.INFO,
        Notice.Kind.WARNING,
        Notice.Kind.FINISH,
    ):
        raise PermissionDenied
    existing = Notice.objects.filter(request_key=key).first()
    if existing:
        if (
            existing.sender_id,
            existing.recipient_id,
            existing.kind,
            existing.text,
        ) != (actor_id, target_id, kind, text):
            raise Conflict("Это обращение уже отправлено с другими параметрами.")
        return existing
    if kind == Notice.Kind.FINISH:
        if target.is_superuser:
            from accounts.models import AuditEvent

            AuditEvent.objects.create(
                actor=actor, subject=target, action="protected_denied", detail="finish"
            )
            return None
        target.finish_required = True
        target.save(update_fields=["finish_required"])
        cancel_for_user(target_id, "Участнику предъявлено требование завершить работу.")
    return Notice.objects.create(
        sender=actor, recipient=target, kind=kind, text=text, request_key=key
    )
