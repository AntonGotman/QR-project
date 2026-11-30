from django.conf import settings
from django.db import models

from catalog.models import Instance, Place


class MovementOperation(models.Model):
    class Action(models.TextChoices):
        INITIAL_PLACEMENT = "initial_place", "Первичное размещение"
        TAKE = "take", "Выдача"
        RETURN = "return", "Возврат"
        REPORT_LOSS = "report_loss", "Сообщение об утере"
        INTAKE = "intake", "Приём на стол"
        FINISH_CHECK = "finish_check", "Завершение проверки"

    class Outcome(models.TextChoices):
        PLACED = "placed", "Предмет размещён"
        TAKEN = "taken", "Предмет выдан"
        ALREADY_HELD = "already_held", "Предмет уже выдан"
        RETURNED = "returned", "Предмет возвращён"
        LOSS_REPORTED = "loss_reported", "Утеря отмечена"
        ACCEPTED = "accepted", "Предмет принят на стол"
        PASSED_PLACED = "passed_placed", "Успешно с назначением места"
        PASSED_RELEASED = "passed_released", "Успешно без назначения места"
        CHECK_FAILED = "check_failed", "Неудовлетворительно"

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    key = models.UUIDField()
    action = models.CharField(max_length=16, choices=Action.choices)
    instance = models.ForeignKey(Instance, on_delete=models.PROTECT)
    to_place = models.ForeignKey(Place, null=True, on_delete=models.PROTECT)
    outcome = models.CharField(max_length=16, choices=Outcome.choices)
    reason = models.CharField(max_length=240, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["actor", "key"], name="movement_actor_key_unique"),
        ]


class MovementEvent(models.Model):
    operation = models.OneToOneField(
        MovementOperation, on_delete=models.PROTECT, related_name="event"
    )
    from_place = models.ForeignKey(Place, null=True, on_delete=models.PROTECT)
    previous_holder = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+",
    )
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-occurred_at", "-pk"]
