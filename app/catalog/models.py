from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models

from .labels import NUMBER_LENGTH, PUBLIC_NUMBER

validate_public_number = RegexValidator(rf"\A{PUBLIC_NUMBER}\Z")


class Place(models.Model):
    number = models.CharField(max_length=NUMBER_LENGTH, unique=True, validators=[validate_public_number])
    name = models.CharField(max_length=160)


class Instance(models.Model):
    class Position(models.TextChoices):
        AT_PLACE = "at_place", "На месте"
        WITH_HOLDER = "with_holder", "У держателя"

    number = models.CharField(max_length=NUMBER_LENGTH, unique=True, validators=[validate_public_number])
    name = models.CharField(max_length=160)
    place = models.ForeignKey(Place, null=True, on_delete=models.PROTECT)
    holder = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    position = models.CharField(max_length=16, choices=Position.choices, default=Position.AT_PLACE)
    position_version = models.PositiveBigIntegerField(default=0)

    class Meta:
        permissions = [("take_instance", "Can take instance")]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(position="at_place", place__isnull=False, holder__isnull=True)
                    | models.Q(position="with_holder", place__isnull=True, holder__isnull=False)
                ),
                name="instance_position_matches_place_or_holder",
            ),
        ]

    @property
    def is_available(self):
        return self.position == self.Position.AT_PLACE
