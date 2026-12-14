from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

from .labels import NUMBER_LENGTH, PUBLIC_NUMBER

validate_public_number = RegexValidator(rf"\A{PUBLIC_NUMBER}\Z")
INSPECTION_DESK_NAME = "Стол администратора"


class Place(models.Model):
    number = models.CharField(max_length=NUMBER_LENGTH, unique=True, validators=[validate_public_number])
    name = models.CharField(max_length=160)
    description = models.CharField(max_length=240, blank=True)
    description_version = models.PositiveIntegerField(default=0, editable=False)
    inspection_desk = models.BooleanField(null=True, unique=True, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(inspection_desk__isnull=True) | models.Q(inspection_desk=True),
                name="inspection_desk_marker",
            ),
        ]

    def __str__(self):
        return f"{self.name} · {self.number}"


class Instance(models.Model):
    class Icon(models.TextChoices):
        BOX = "box", "Коробка"
        TOOL = "tool", "Дрель"
        SCREWDRIVER = "screwdriver", "Отвёртка"
        WRENCH = "wrench", "Ключ"
        CASE = "case", "Кейс"
        METER = "meter", "Прибор"
        TAPE = "tape", "Рулетка"
        TORCH = "torch", "Фонарик"
        CABLE = "cable", "Кабель"
        HELMET = "helmet", "Каска"

    class Position(models.TextChoices):
        AWAITING_PLACEMENT = "awaiting_place", "Ожидает первичного размещения"
        AT_PLACE = "at_place", "На месте"
        WITH_HOLDER = "with_holder", "У держателя"
        UNDER_INSPECTION = "under_inspection", "Проверяется"
        RELEASED = "released", "Освобождён после проверки"
        CHECK_FAILED = "check_failed", "Проверка не пройдена"

    UNPLACED_POSITIONS = (Position.AWAITING_PLACEMENT, Position.RELEASED)
    AVAILABLE_POSITIONS = (Position.AT_PLACE, *UNPLACED_POSITIONS)

    number = models.CharField(max_length=NUMBER_LENGTH, unique=True, validators=[validate_public_number])
    name = models.CharField(max_length=160)
    description = models.CharField(max_length=240, blank=True)
    description_version = models.PositiveIntegerField(default=0, editable=False)
    model_name = models.CharField("Модель", max_length=160, blank=True)
    manufacturer = models.CharField("Производитель", max_length=160, blank=True)
    inventory_number = models.CharField("Инвентарный номер", max_length=160, blank=True)
    serial_number = models.CharField("Серийный номер", max_length=160, blank=True)
    EXTRA_FIELDS = ("model_name", "manufacturer", "inventory_number", "serial_number")
    icon = models.CharField(max_length=12, choices=Icon.choices, default=Icon.BOX)
    place = models.ForeignKey(Place, blank=True, null=True, on_delete=models.PROTECT)
    holder = models.ForeignKey(settings.AUTH_USER_MODEL, blank=True, null=True, on_delete=models.PROTECT)
    position = models.CharField(max_length=16, choices=Position.choices, default=Position.AT_PLACE)
    position_version = models.PositiveBigIntegerField(default=0)
    is_lost = models.BooleanField(default=False)

    class Meta:
        permissions = [("take_instance", "Can take instance")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(position="awaiting_place", place__isnull=True, holder__isnull=True)
                    | models.Q(position="at_place", place__isnull=False, holder__isnull=True)
                    | models.Q(position="with_holder", place__isnull=True, holder__isnull=False)
                    | models.Q(position="under_inspection", place__isnull=False, holder__isnull=True)
                    | models.Q(position="released", place__isnull=True, holder__isnull=True)
                    | models.Q(position="check_failed", place__isnull=False, holder__isnull=True)
                ),
                name="instance_inspection_position_consistent",
            ),
            models.CheckConstraint(
                condition=models.Q(is_lost=False) | models.Q(position="with_holder"),
                name="lost_instance_requires_holder",
            ),
        ]

    @property
    def is_available(self):
        return self.position in self.AVAILABLE_POSITIONS

    @property
    def catalog_status(self):
        if self.position in self.UNPLACED_POSITIONS:
            return "Не размещено"
        if self.is_available:
            return "Доступен"
        return self.get_position_display()

    @property
    def is_on_inspection_desk(self):
        return self.position in (self.Position.UNDER_INSPECTION, self.Position.CHECK_FAILED)


class CardEdit(models.Model):
    instance = models.ForeignKey(Instance, on_delete=models.PROTECT, null=True, related_name="edits")
    place = models.ForeignKey(Place, on_delete=models.PROTECT, null=True, related_name="edits")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    edited_at = models.DateTimeField(auto_now_add=True)
    changes = models.JSONField()

    class Meta:
        ordering = ["-edited_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(instance__isnull=False, place__isnull=True)
                | models.Q(instance__isnull=True, place__isnull=False),
                name="card_edit_one_record",
            ),
        ]


class CardPhoto(models.Model):
    instance = models.OneToOneField(Instance, on_delete=models.CASCADE, null=True, related_name="photo")
    place = models.OneToOneField(Place, on_delete=models.CASCADE, null=True, related_name="photo")
    image = models.BinaryField()
    thumbnail = models.BinaryField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(instance__isnull=False, place__isnull=True)
                | models.Q(instance__isnull=True, place__isnull=False),
                name="card_photo_one_record",
            ),
        ]
