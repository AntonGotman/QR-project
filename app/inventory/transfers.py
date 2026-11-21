"""Group handovers. Serialize all terminal transitions with other inventory commands."""

import uuid
from datetime import timedelta
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone

from accounts.models import User
from .models import Event, Item, Transfer, TransferLine
from .services import Conflict, lock_catalog, position_snapshot

LEASE = timedelta(seconds=20)
WAITING = Transfer.State.WAITING


def cancel_groups(groups, reason):
    groups.filter(state=WAITING).update(
        state=Transfer.State.CANCELLED, finished_at=timezone.now(), reason=reason
    )


def cancel_for_user(pk, reason):
    cancel_groups(Transfer.objects.filter(Q(sender_id=pk) | Q(receiver_id=pk)), reason)


def cancel_for_items(ids, reason):
    groups = TransferLine.objects.filter(item_id__in=ids).values("transfer_id")
    cancel_groups(Transfer.objects.filter(pk__in=groups), reason)


@transaction.atomic
def expire():
    lock_catalog()
    cancel_groups(
        Transfer.objects.filter(live_until__lte=timezone.now()),
        "Истекло время связи с отправителем.",
    )


def eligible(item, sender, version):
    return (
        item.holder_id == sender
        and item.period_id
        and item.version == version
        and not item.archived
        and item.technical == Item.Technical.READY
    )


@transaction.atomic
def create_group(sender, receiver, draft):
    lock_catalog()
    expire()
    users = {
        u.pk: u
        for u in User.objects.select_for_update()
        .filter(pk__in=[sender, receiver])
        .order_by("pk")
    }
    if (
        sender == receiver
        or receiver not in users
        or not all(u.can_work for u in users.values())
    ):
        raise Conflict("Для передачи нужны два разных активных сотрудника.")
    current = Transfer.objects.filter(pk=draft["key"], sender_id=sender).first()
    if current:
        if current.receiver_id != receiver:
            raise Conflict("Этот запрос уже использован для другого получателя.")
        return current
    if Transfer.objects.filter(sender_id=sender, state=WAITING).exists():
        raise Conflict("Сначала завершите или отмените текущую передачу.")
    versions = dict(draft["lines"])
    rows = list(Item.objects.select_for_update().filter(pk__in=versions).order_by("pk"))
    if (
        not rows
        or len(rows) != len(versions)
        or not all(eligible(i, sender, versions[i.pk]) for i in rows)
    ):
        raise Conflict("Состав изменился. Выберите свои предметы заново.")
    group = Transfer.objects.create(
        pk=draft["key"],
        sender_id=sender,
        receiver_id=receiver,
        screen=uuid.uuid4(),
        live_until=timezone.now() + LEASE,
    )
    TransferLine.objects.bulk_create(
        [
            TransferLine(transfer=group, item=i, version=i.version, name=i.name)
            for i in rows
        ]
    )
    return group


@transaction.atomic
def update_group(pk, actor_id, command, *, scanned=None, screen=None):
    clock = lock_catalog()
    group = get_object_or_404(Transfer.objects.select_for_update(), pk=pk)
    if actor_id not in (group.sender_id, group.receiver_id):
        raise PermissionDenied
    if command in ("heartbeat", "cancel") and (
        actor_id != group.sender_id or str(group.screen) != screen
    ):
        raise PermissionDenied
    if command == "accept" and (
        actor_id != group.receiver_id or scanned != ("us", group.sender_id)
    ):
        raise Conflict("Отсканируйте персональную метку отправителя этой группы.")
    if group.state != WAITING:
        return group
    users = {
        u.pk: u
        for u in User.objects.select_for_update()
        .filter(pk__in=[group.sender_id, group.receiver_id])
        .order_by("pk")
    }
    now = timezone.now()
    reason = ""
    if now >= group.live_until:
        reason = "Истекло время связи с отправителем."
    elif not all(u.can_work for u in users.values()):
        reason = "Изменился доступ участника."
    elif command == "cancel":
        reason = "Отправитель отменил передачу."
    elif command == "heartbeat":
        group.live_until = now + LEASE
        group.save(update_fields=["live_until"])
    elif command == "accept":
        versions = dict(group.lines.values_list("item_id", "version"))
        rows = list(
            Item.objects.select_for_update().filter(pk__in=versions).order_by("pk")
        )
        if not all(eligible(i, group.sender_id, versions[i.pk]) for i in rows):
            reason = "Один из предметов уже изменился."
        else:
            for item in rows:
                before = position_snapshot(item)
                item.holder = users[group.receiver_id]
                item.version += 1
                item.save(update_fields=["holder", "version"])
                clock.sequence += 1
                Event.objects.create(
                    actor=users[actor_id],
                    item=item,
                    subject=str(item),
                    action="Передача",
                    before=before,
                    after=position_snapshot(item),
                    period=item.period,
                    sequence=clock.sequence,
                    transfer=group,
                )
            clock.save(update_fields=["sequence"])
            group.state, group.finished_at = Transfer.State.DONE, now
            group.save(update_fields=["state", "finished_at"])
    if reason:
        group.state, group.finished_at, group.reason = (
            Transfer.State.CANCELLED,
            now,
            reason,
        )
        group.save(update_fields=["state", "finished_at", "reason"])
    return group
