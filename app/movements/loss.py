from django.db import transaction

from .commands import MovementConflict, lock_employee, lock_instance, previous_outcome, record_movement
from .models import MovementOperation

NOT_HOLDER = "Сообщить об утере может только текущий держатель предмета."


def check_loss_holder(instance, actor_id):
    if instance.holder_id != actor_id:
        raise MovementConflict(NOT_HOLDER)


@transaction.atomic
def report_instance_loss(*, actor_id, number, key, position_version):
    actor = lock_employee(actor_id)
    instance = lock_instance(number, error="Предмет не найден.")
    check_loss_holder(instance, actor.pk)
    if instance.position_version != position_version:
        raise MovementConflict("Положение предмета изменилось. Откройте подтверждение заново.")

    action = MovementOperation.Action.REPORT_LOSS
    previous = previous_outcome(actor, key, action, number)
    if previous is not None:
        return previous
    if instance.is_lost:
        return MovementOperation.Outcome.LOSS_REPORTED

    return record_movement(
        actor=actor, key=key, action=action, instance=instance,
        outcome=MovementOperation.Outcome.LOSS_REPORTED,
    )
