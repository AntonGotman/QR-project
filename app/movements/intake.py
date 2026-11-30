from uuid import uuid4

from django.db import transaction

from catalog.models import Instance, Place

from .commands import MovementConflict, lock_administrator, lock_instance, previous_outcome, record_movement
from .models import MovementOperation

INTAKE_SCAN = "intake_scan"
SCAN_REQUIRED = "Сначала отсканируйте метку этого предмета для приёма."
DESK_REQUIRED = "Зарегистрируйте стол администратора для приёма предметов."
STALE_SCAN = "Положение предмета изменилось. Отсканируйте метку заново."


def new_intake_scan(instance, desk):
    return {
        "key": str(uuid4()), "instance_id": instance.pk, "number": instance.number,
        "position_version": instance.position_version, "desk_number": desk.number,
    }


def require_intake_scan(session, number, key):
    scan = session.get(INTAKE_SCAN)
    if not scan or (scan["number"], scan["key"]) != (number, str(key)):
        raise MovementConflict(SCAN_REQUIRED)
    return scan


def check_intake_position(instance, scan=None):
    if scan is not None and instance.position_version != scan["position_version"]:
        raise MovementConflict(STALE_SCAN)
    if instance.position == Instance.Position.UNDER_INSPECTION:
        raise MovementConflict("Предмет уже на столе администратора.")
    if instance.position == Instance.Position.AWAITING_PLACEMENT:
        raise MovementConflict("Предмет ожидает первичного размещения.")


@transaction.atomic
def intake_instance(*, actor_id, number, key, desk_number, reason, session):
    actor = lock_administrator(actor_id)
    action = MovementOperation.Action.INTAKE
    previous = previous_outcome(actor, key, action, number, desk_number, reason=reason)
    if previous is not None:
        return previous

    scan = require_intake_scan(session, number, key)
    if desk_number != scan["desk_number"]:
        raise MovementConflict("Стол не совпадает со столом при сканировании. Начните приём заново.")
    instance = lock_instance(number, instance_id=scan["instance_id"], error=SCAN_REQUIRED)
    check_intake_position(instance, scan)
    desk = Place.objects.select_for_update().filter(number=desk_number, inspection_desk=True).first()
    if desk is None:
        raise MovementConflict(DESK_REQUIRED)

    return record_movement(
        actor=actor, key=key, action=action, instance=instance, place=desk, reason=reason,
        outcome=MovementOperation.Outcome.ACCEPTED,
    )
