import secrets

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction

from . import CATALOG_DIGITS

MAX_ATTEMPTS = 12


class NumberUnavailable(Exception):
    def __init__(self):
        super().__init__("Не удалось присвоить свободный номер. Повторите создание.")


class Reservation(models.Model):
    """No cascading owner link: a retired number stays reserved."""

    number = models.CharField(max_length=CATALOG_DIGITS, primary_key=True, editable=False)


def reserve_number(length):
    # The caller's transaction also covers the object. Only roll back the
    # conflicting INSERT before retrying, never the surrounding operation.
    for _ in range(MAX_ATTEMPTS):
        candidate = str(secrets.randbelow(10 ** length)).zfill(length)
        try:
            with transaction.atomic():
                Reservation.objects.create(number=candidate)
        except IntegrityError:
            if not Reservation.objects.filter(pk=candidate).exists():
                raise
        else:
            return candidate
    raise NumberUnavailable()


class NumberedRecord(models.Model):
    legacy_pattern = None

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        length = self._meta.get_field("number").max_length
        if self._state.adding:
            # Only legacy fixtures supply eight-digit catalog numbers.
            if self.legacy_pattern and self.legacy_pattern.fullmatch(self.number or ""):
                return super().save(*args, **kwargs)
            with transaction.atomic():
                self.number = reserve_number(length)
                return super().save(*args, **kwargs)

        fields = kwargs.get("update_fields")
        if fields is None or "number" in fields:
            original = type(self).objects.values_list("number", flat=True).get(pk=self.pk)
            if self.number != original:
                raise ValidationError("Публичный номер нельзя изменить.")
        return super().save(*args, **kwargs)
