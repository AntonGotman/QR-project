import os
from pathlib import Path

import qrcode
from PIL import Image
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.access import grant_employee_permissions
from accounts.models import AccessProfile
from catalog.labels import ITEM, PLACE, label_value
from catalog.models import Instance, Place

DEMO_USERNAME = "demo-employee"
DEMO_EMAIL = "demo-employee@example.test"
DEMO_PASSWORD = "qrtrail-demo-only"
DRILL_NAME = "Дрель"


class Command(BaseCommand):
    help = "Create the QRTrail demo employee, two drills, and two places."

    def add_arguments(self, parser):
        parser.add_argument("--labels-dir", type=Path, help="Write sample PNG labels to this directory.")
        parser.add_argument("--legacy", action="store_true", help="Load the original T01 fixtures with matching IDs.")

    def handle(self, *args, labels_dir, legacy, **options):
        if not settings.DEMO_MODE:
            raise CommandError("Seed data requires QRTRAIL_DEMO=1.")

        with transaction.atomic():
            self.create_demo_employee()
            # Existing phone stands must keep their printed labels and issued items.
            legacy = legacy or Instance.objects.filter(number="00000001", name=DRILL_NAME).exists()
            first = self.create_drill_at_place(1, "Стеллаж А", legacy)
            second = self.create_drill_at_place(2, "Стеллаж Б", legacy)

        if labels_dir:
            self.write_labels(labels_dir, first, second)
        for drill, place in (first, second):
            self.stdout.write(f"{drill.name} {drill.number} · {place.name} {place.number}")
        self.stdout.write(self.style.SUCCESS("Demo data ready: demo-employee, two drills, two places."))

    def create_demo_employee(self):
        phone_password = os.getenv("QR_PHONE_PASSWORD")
        password = phone_password or DEMO_PASSWORD
        employee, created = get_user_model().objects.get_or_create(
            username=DEMO_USERNAME, defaults={"password": make_password(password)}
        )
        if not (
            employee.is_active
            and not employee.is_superuser
            and not employee.is_staff
        ):
            raise CommandError("The existing demo-employee differs from the demo account.")
        if not created and not employee.user_permissions.filter(
            content_type__app_label="catalog", codename="view_instance",
        ).exists():
            raise CommandError("The existing demo-employee lacks the demo permission.")
        if not employee.check_password(password):
            if not phone_password or not employee.check_password(DEMO_PASSWORD):
                raise CommandError("The existing demo-employee differs from the demo account.")
            employee.set_password(password)
            employee.save(update_fields=["password"])
        now = timezone.now()
        profile, _ = AccessProfile.objects.get_or_create(user=employee, defaults={
            "email": DEMO_EMAIL, "email_verified_at": now, "approved_at": now, "approved_by": employee,
        })
        if profile.email != DEMO_EMAIL or profile.role != AccessProfile.Role.EMPLOYEE or not profile.is_approved:
            raise CommandError("The existing demo-employee profile differs from the demo profile.")
        grant_employee_permissions(employee)

    def create_drill_at_place(self, index, place_name, legacy):
        if legacy:
            place_key = item_key = {"number": f"{index:08d}"}
        else:
            place_key = {"description": f"QRTrail demo M{index}"}
            item_key = {"inventory_number": f"QRTrail demo D{index}"}
        place, _ = Place.objects.get_or_create(**place_key, defaults={"name": place_name})
        drill, _ = Instance.objects.get_or_create(**item_key, defaults={"name": DRILL_NAME, "place": place})
        if place.name != place_name or drill.name != DRILL_NAME:
            raise CommandError(f"Existing demo data differs at pair {index}.")
        return drill, place

    def write_labels(self, directory, first, second):
        first_drill, first_place = first
        second_drill, second_place = second
        foreign_origin = "https://qrtrail-b.example"
        if settings.QR_ORIGIN == foreign_origin:
            foreign_origin = "https://qrtrail-a.example"

        labels = {
            "drill-1": label_value(ITEM, first_drill.number),
            "drill-1-copy": label_value(ITEM, first_drill.number),
            "drill-2": label_value(ITEM, second_drill.number),
            "place-1": label_value(PLACE, first_place.number),
            "place-2": label_value(PLACE, second_place.number),
            "foreign-drill-1": label_value(ITEM, first_drill.number, origin=foreign_origin),
            "foreign-place-2": label_value(PLACE, second_place.number, origin=foreign_origin),
        }
        directory.mkdir(parents=True, exist_ok=True)
        for name, value in labels.items():
            qrcode.make(value).save(directory / f"{name}.png")
        Image.new("RGB", (256, 256), "white").save(directory / "no-qr.png")
