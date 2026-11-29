from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied

from accounts.access import VIEW_INSTANCE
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


def previous_outcome(employee, key, action, number, place_number=None):
    operation = (
        MovementOperation.objects.select_related("instance", "to_place")
        .filter(actor=employee, key=key).first()
    )
    if operation is None:
        return None

    saved_place_number = operation.to_place.number if operation.to_place else None
    if (operation.action, operation.instance.number, saved_place_number) != (action, number, place_number):
        raise MovementConflict("Этот ключ операции уже использован с другими параметрами.")
    return operation.outcome


def lock_instance(instance_id, number, *, error):
    instance = Instance.objects.select_for_update().filter(pk=instance_id, number=number).first()
    if instance is None:
        raise MovementConflict(error)
    return instance


def record_movement(*, actor, key, action, instance, outcome, place=None, holder=None):
    # Both callers already hold the instance lock inside their transaction.
    operation = MovementOperation.objects.create(
        actor=actor, key=key, action=action, instance=instance, outcome=outcome, to_place=place,
    )
    if place is None and holder is None:
        return operation.outcome

    from_place_id = instance.place_id
    instance.place = place
    instance.holder = holder
    instance.position = Instance.Position.WITH_HOLDER if holder else Instance.Position.AT_PLACE
    instance.position_version += 1
    instance.save(update_fields=["place", "holder", "position", "position_version"])
    MovementEvent.objects.create(operation=operation, from_place_id=from_place_id)
    return operation.outcome
