from pathlib import Path

import qrcode
from PIL import Image
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.access import VIEW_INSTANCE
from catalog.labels import ITEM, PLACE, label_value
from catalog.models import Instance, Place

DEMO_USERNAME = "demo-employee"
DEMO_PASSWORD = "qrtrail-demo-only"
DRILL_NAME = "Дрель"


class Command(BaseCommand):
    help = "Create the QRTrail demo employee, two drills, and two places."

    def add_arguments(self, parser):
        parser.add_argument("--labels-dir", type=Path, help="Write sample PNG labels to this directory.")

    def handle(self, *args, labels_dir, **options):
        if not settings.DEMO_MODE:
            raise CommandError("Seed data requires QRTRAIL_DEMO=1.")

        with transaction.atomic():
            self.create_demo_employee()
            first_place = self.create_drill_at_place("00000001", "Стеллаж А")
            second_place = self.create_drill_at_place("00000002", "Стеллаж Б")

        if labels_dir:
            self.write_labels(labels_dir, first_place.number, second_place.number)
        self.stdout.write(self.style.SUCCESS("Demo data ready: demo-employee, two drills, two places."))

    def create_demo_employee(self):
        employee, created = get_user_model().objects.get_or_create(
            username=DEMO_USERNAME, defaults={"password": make_password(DEMO_PASSWORD)}
        )
        if created:
            app_label, codename = VIEW_INSTANCE.split(".")
            employee.user_permissions.add(
                Permission.objects.get(content_type__app_label=app_label, codename=codename)
            )
        if not (
            employee.is_active
            and not employee.is_superuser
            and not employee.is_staff
            and employee.has_perm(VIEW_INSTANCE)
            and employee.check_password(DEMO_PASSWORD)
        ):
            raise CommandError("The existing demo-employee differs from the demo account.")

    def create_drill_at_place(self, number, place_name):
        place, _ = Place.objects.get_or_create(number=number, defaults={"name": place_name})
        drill, _ = Instance.objects.get_or_create(
            number=number, defaults={"name": DRILL_NAME, "place": place}
        )
        if place.name != place_name or drill.name != DRILL_NAME or drill.place_id != place.pk:
            raise CommandError(f"Existing demo data differs at number {number}.")
        return place

    def write_labels(self, directory, first_number, second_number):
        foreign_origin = "https://qrtrail-b.example"
        if settings.QR_ORIGIN == foreign_origin:
            foreign_origin = "https://qrtrail-a.example"

        labels = {
            "drill-1": label_value(ITEM, first_number),
            "drill-1-copy": label_value(ITEM, first_number),
            "drill-2": label_value(ITEM, second_number),
            "place-1": label_value(PLACE, first_number),
            "place-2": label_value(PLACE, second_number),
            "foreign-drill-1": label_value(ITEM, first_number, origin=foreign_origin),
        }
        directory.mkdir(parents=True, exist_ok=True)
        for name, value in labels.items():
            qrcode.make(value).save(directory / f"{name}.png")
        Image.new("RGB", (256, 256), "white").save(directory / "no-qr.png")
