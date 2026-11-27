import re
from io import BytesIO

from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
import qrcode
from qrcode.image.svg import SvgPathImage


def label_url(entity, pk):
    return settings.PUBLIC_ORIGIN + reverse("external_" + entity, args=[pk])


def public_number(value):
    match = re.fullmatch(r"(?:ID\s+)?([0-9]{10})", value.strip(), re.IGNORECASE)
    return int(match[1]) if match else None


def parse_label(value):
    prefix = settings.PUBLIC_ORIGIN + "/q/"
    if not value.startswith(prefix):
        return None
    catalog = re.fullmatch(r"catalog/([0-9]{10})/", value[len(prefix):])
    if catalog:
        from .models import Item, Place

        number = int(catalog[1])
        entity, model = ("place", Place) if number >= Place.number_start else ("item", Item)
        pk = model.objects.filter(public_number=number).values_list("pk", flat=True).first()
        return (entity, pk) if pk is not None else None
    employee = re.fullmatch(r"employee/([0-9]{8})/", value[len(prefix):])
    if employee:
        from accounts.models import User

        pk = User.objects.filter(us=employee[1]).values_list("pk", flat=True).first()
        return ("us", pk) if pk is not None else None
    match = re.fullmatch(r"(us|item|place)/([1-9][0-9]{0,18})/", value[len(prefix) :])
    if not match or int(match[2]) > 2**63 - 1:
        return None
    return match[1], int(match[2])


def qr_svg(entity, pk):
    buffer = BytesIO()
    qrcode.make(label_url(entity, pk), image_factory=SvgPathImage).save(buffer)
    return HttpResponse(buffer.getvalue(), content_type="image/svg+xml")
