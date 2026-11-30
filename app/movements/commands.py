from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied

from accounts.access import VIEW_INSTANCE, approved_for
from accounts.models import AccessProfile
from catalog.models import Instance

from .models import MovementEvent, MovementOperation


class MovementConflict(Exception):
    pass


def lock_employee(actor_id):
    # Serialize retries for a key within one employee, then lock the instance.
    employee = get_user_model().objects.select_for_update().filter(pk=actor_id).first()
    if employee is None or not employee.has_perm(VIEW_INSTANCE):
        raise PermissionDenied
    return employee


def lock_administrator(actor_id):
    administrator = get_user_model().objects.select_for_update().filter(pk=actor_id).first()
    if administrator is None or not approved_for(administrator, AccessProfile.Role.ADMINISTRATOR):
        raise PermissionDenied
    return administrator


def previous_outcome(actor, key, action, number, place_number=None, *, reason="", outcome=None):
    operation = (
        MovementOperation.objects.select_related("instance", "to_place")
        .filter(actor=actor, key=key).first()
    )
    if operation is None:
        return None

    saved_place_number = operation.to_place.number if operation.to_place else None
    if (operation.action, operation.instance.number, saved_place_number, operation.reason) != (
        action, number, place_number, reason,
    ) or (outcome is not None and operation.outcome != outcome):
        raise MovementConflict("Этот ключ операции уже использован с другими параметрами.")
    return operation.outcome


def lock_instance(number, *, error, instance_id=None):
    instances = Instance.objects.select_for_update().filter(number=number)
    if instance_id is not None:
        instances = instances.filter(pk=instance_id)
    instance = instances.first()
    if instance is None:
        raise MovementConflict(error)
    return instance


def record_movement(
    *, actor, key, action, instance, outcome, place=None, holder=None, reason="", position=None,
):
    # The caller already holds the instance lock inside its transaction.
    operation = MovementOperation.objects.create(
        actor=actor, key=key, action=action, instance=instance, outcome=outcome, to_place=place, reason=reason,
    )
    from_place_id = instance.place_id
    previous_holder_id = None
    if action == MovementOperation.Action.REPORT_LOSS:
        instance.is_lost = True
        instance.save(update_fields=["is_lost"])
    elif position is not None or place is not None or holder is not None:
        if action == MovementOperation.Action.INTAKE:
            previous_holder_id = instance.holder_id
            position = Instance.Position.UNDER_INSPECTION
            instance.is_lost = False
        if position == Instance.Position.CHECK_FAILED:
            place = instance.place
        instance.position = position or (Instance.Position.WITH_HOLDER if holder else Instance.Position.AT_PLACE)
        instance.place = place
        instance.holder = holder
        instance.position_version += 1
        instance.save(update_fields=["place", "holder", "position", "position_version", "is_lost"])
    else:
        return operation.outcome

    MovementEvent.objects.create(
        operation=operation, from_place_id=from_place_id, previous_holder_id=previous_holder_id,
    )
    return operation.outcome
