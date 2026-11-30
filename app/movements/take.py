from django.core.exceptions import PermissionDenied
from django.db import transaction

from accounts.access import TAKE_INSTANCE
from catalog.models import Instance

from .commands import MovementConflict, lock_employee, lock_instance, previous_outcome, record_movement
from .models import MovementOperation
from .scan import SCAN_REQUIRED


@transaction.atomic
def take_instance(*, actor_id, number, key, scan):
    actor = lock_employee(actor_id)
    if not actor.has_perm(TAKE_INSTANCE):
        raise PermissionDenied

    action = MovementOperation.Action.TAKE
    previous = previous_outcome(actor, key, action, number)
    if previous is not None:
        return previous

    if not scan or scan["key"] != str(key):
        raise MovementConflict(SCAN_REQUIRED)

    instance = lock_instance(number, instance_id=scan["instance_id"], error=SCAN_REQUIRED)
    if instance.position == Instance.Position.AWAITING_PLACEMENT:
        raise MovementConflict("Предмет ожидает первичного размещения.")
    if instance.position == Instance.Position.UNDER_INSPECTION:
        raise MovementConflict("Предмет проверяется. Выдача недоступна.")
    if instance.position == Instance.Position.CHECK_FAILED:
        raise MovementConflict("Предмет не прошёл проверку. Выдача недоступна.")
    outcome = MovementOperation.Outcome.ALREADY_HELD
    if instance.is_available:
        if instance.position_version != scan.get("position_version", 0):
            raise MovementConflict("Положение предмета изменилось. Отсканируйте его заново.")
        outcome = MovementOperation.Outcome.TAKEN

    return record_movement(
        actor=actor, key=key, action=action, instance=instance, outcome=outcome,
        holder=actor if outcome == MovementOperation.Outcome.TAKEN else None,
    )
