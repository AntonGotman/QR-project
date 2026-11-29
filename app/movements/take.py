from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction

from accounts.access import can_take_instance
from catalog.models import Instance

from .models import MovementEvent, MovementOperation
from .scan import SCAN_REQUIRED


class TakeConflict(Exception):
    pass


@transaction.atomic
def take_instance(*, actor_id, number, key, scan):
    # Always lock the actor first to serialize commands with the same actor and key.
    actor = get_user_model().objects.select_for_update().filter(pk=actor_id).first()
    if actor is None or not can_take_instance(actor):
        raise PermissionDenied

    previous = MovementOperation.objects.select_related("instance").filter(actor=actor, key=key).first()
    if previous:
        if previous.action != MovementOperation.Action.TAKE or previous.instance.number != number:
            raise TakeConflict("Этот ключ операции уже использован с другими параметрами.")
        return previous.outcome

    if not scan or scan["key"] != str(key):
        raise TakeConflict(SCAN_REQUIRED)

    instance = Instance.objects.select_for_update().filter(pk=scan["instance_id"], number=number).first()
    if instance is None:
        raise TakeConflict(SCAN_REQUIRED)

    outcome = (
        MovementOperation.Outcome.TAKEN if instance.is_available
        else MovementOperation.Outcome.ALREADY_HELD
    )
    operation = MovementOperation.objects.create(
        actor=actor, key=key, action=MovementOperation.Action.TAKE,
        instance=instance, outcome=outcome,
    )
    if outcome == MovementOperation.Outcome.TAKEN:
        source_id = instance.place_id
        instance.place = None
        instance.holder = actor
        instance.position = Instance.Position.WITH_HOLDER
        instance.save(update_fields=["place", "holder", "position"])
        MovementEvent.objects.create(operation=operation, from_place_id=source_id)
    return outcome
