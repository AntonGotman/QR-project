from django.db import transaction

from catalog.models import Instance, Place

from .commands import MovementConflict, lock_administrator, lock_instance, previous_outcome, record_movement
from .models import MovementOperation

Outcome = MovementOperation.Outcome
RESULT_POSITIONS = {
    Outcome.PASSED_PLACED: Instance.Position.AT_PLACE,
    Outcome.PASSED_RELEASED: Instance.Position.RELEASED,
    Outcome.CHECK_FAILED: Instance.Position.CHECK_FAILED,
}
NOT_UNDER_INSPECTION = "Завершить можно только открытую проверку предмета на столе администратора."
STALE_INSPECTION = "Положение предмета изменилось. Откройте карточку заново."


@transaction.atomic
def finish_inspection(*, actor_id, number, key, position_version, outcome, place_number, reason):
    actor = lock_administrator(actor_id)
    action = MovementOperation.Action.FINISH_CHECK
    position = RESULT_POSITIONS.get(outcome)
    if position is None:
        raise MovementConflict("Выберите результат проверки.")
    if outcome == Outcome.PASSED_PLACED and not place_number:
        raise MovementConflict("Выберите обычное место назначения.")
    if outcome != Outcome.PASSED_PLACED and place_number:
        raise MovementConflict("Место можно указать при успешной проверке с назначением места.")
    if outcome == Outcome.CHECK_FAILED and not reason:
        raise MovementConflict("Укажите причину неудовлетворительного результата.")

    previous = previous_outcome(actor, key, action, number, place_number, reason=reason, outcome=outcome)
    if previous is not None:
        return previous

    instance = lock_instance(number, error=NOT_UNDER_INSPECTION)
    if instance.position != Instance.Position.UNDER_INSPECTION or not instance.place.inspection_desk:
        raise MovementConflict(NOT_UNDER_INSPECTION)
    if instance.position_version != position_version:
        raise MovementConflict(STALE_INSPECTION)

    place = None
    if place_number:
        place = Place.objects.select_for_update().filter(number=place_number, inspection_desk__isnull=True).first()
        if place is None:
            raise MovementConflict("Обычное место назначения недоступно.")

    return record_movement(
        actor=actor, key=key, action=action, instance=instance, outcome=outcome,
        place=place, reason=reason, position=position,
    )
