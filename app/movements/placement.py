from django.db import transaction

from catalog.models import Instance, Place

from .commands import MovementConflict, lock_administrator, lock_instance, previous_outcome, record_movement
from .models import MovementOperation


@transaction.atomic
def place_instance_for_first_time(*, actor_id, number, place_number, key):
    actor = lock_administrator(actor_id)

    action = MovementOperation.Action.INITIAL_PLACEMENT
    previous = previous_outcome(actor, key, action, number, place_number)
    if previous is not None:
        return previous

    instance = lock_instance(number, error="Предмет не найден.")
    if instance.position != Instance.Position.AWAITING_PLACEMENT:
        raise MovementConflict("Предмет уже прошёл первичное размещение.")

    place = Place.objects.select_for_update().filter(number=place_number, inspection_desk__isnull=True).first()
    if place is None:
        raise MovementConflict("Выбранное место недоступно.")

    return record_movement(
        actor=actor, key=key, action=action, instance=instance, place=place,
        outcome=MovementOperation.Outcome.PLACED,
    )
