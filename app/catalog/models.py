from django.core.validators import RegexValidator
from django.db import models

from .labels import NUMBER_LENGTH, PUBLIC_NUMBER

validate_public_number = RegexValidator(rf"\A{PUBLIC_NUMBER}\Z")


class Place(models.Model):
    number = models.CharField(max_length=NUMBER_LENGTH, unique=True, validators=[validate_public_number])
    name = models.CharField(max_length=160)


class Instance(models.Model):
    number = models.CharField(max_length=NUMBER_LENGTH, unique=True, validators=[validate_public_number])
    name = models.CharField(max_length=160)
    place = models.ForeignKey(Place, on_delete=models.PROTECT)
