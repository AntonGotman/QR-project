from io import StringIO
from unittest.mock import patch
from uuid import uuid4
from xml.etree import ElementTree

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.testing import create_approved_profile
from movements.models import MovementEvent, MovementOperation
from movements.scan import TAKE_SCAN
from scanning.scan_photos import read_qr

from .labels import ITEM, PLACE, label_value
from .models import Instance, Place

FIRST = "00000001"
SECOND = "00000002"


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        with patch.dict("os.environ", {"QRTRAIL_FIRST_ADMIN_PASSWORD": "CatalogOwner-42693"}):
            call_command("bootstrap_admin", username="catalog-admin", email="admin@example.test", stdout=StringIO())
        cls.admin_user = users.get(username="catalog-admin")
        cls.employee = users.create_user(username="shop-worker")
        create_approved_profile(cls.employee)
        grant_employee_permissions(cls.employee)
        cls.first_place = Place.objects.create(number=FIRST, name="Стеллаж А")
        cls.second_place = Place.objects.create(number=SECOND, name="Стеллаж Б")

    def setUp(self):
        self.admin = Client()
        self.admin.force_login(self.admin_user)
        self.client.force_login(self.employee)

    def create_drill(self, number=None):
        if number is not None:
            return Instance.objects.create(name="Дрель", number=number, position=Instance.Position.AWAITING_PLACEMENT)
        response = self.admin.post(reverse("create_instance"), {"name": "Дрель"})
        drill = Instance.objects.latest("pk")
        self.assertRedirects(response, reverse("catalog_instance", args=[drill.number]))
        self.assertRegex(drill.number, r"^[0-9]{10}$")
        return drill

    def test_admin_creates_two_same_named_instances_with_unique_full_numbers(self):
        first = self.create_drill()
        second = self.create_drill()
        self.assertEqual(first.position, Instance.Position.AWAITING_PLACEMENT)
        self.assertIsNone(first.place_id)
        self.assertIsNone(first.holder_id)
        self.assertEqual(first.name, second.name)
        self.assertNotEqual(first.number, second.number)
        for key in ("q", "number"):
            page = self.admin.get(reverse("catalog"), {key: first.number})
            self.assertContains(page, first.number)
            self.assertNotContains(page, 'id="catalog-number"')
            self.assertEqual(page.context["form"]["q"].value(), first.number)

        for invalid_number in (FIRST, "1", "０００００００３"):
            response = self.admin.post(reverse("create_instance"), {"number": invalid_number, "name": "Дрель"})
            self.assertTrue(response.context["form"].non_field_errors())
        self.assertEqual(Instance.objects.count(), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Instance.objects.filter(pk=first.pk).update(place=self.first_place)

    def test_employee_cannot_open_or_submit_administrator_catalog_actions(self):
        drill = self.create_drill()
        for route, args in (
            ("catalog", []), ("create_place", []), ("create_instance", []),
            ("initial_placement", [drill.number]), ("print_label", [ITEM, drill.number]),
            ("label_png", [ITEM, drill.number]), ("label_svg", [ITEM, drill.number]),
        ):
            url = reverse(route, args=args)
            self.assertEqual(self.client.get(url).status_code, 403)
            self.assertEqual(self.client.post(url, {"number": SECOND, "name": "Стеллаж"}).status_code, 403)
        self.assertEqual(Place.objects.count(), 2)
        self.assertEqual(Instance.objects.count(), 1)

    def test_new_unplaced_item_requires_scan_and_explicit_issue(self):
        drill = self.create_drill()
        url = reverse("take_instance", args=[drill.number])
        self.assertEqual(self.client.post(url, {"key": uuid4()}).status_code, 409)
        self.assertFalse(MovementOperation.objects.exists())

        scanned = self.client.post(reverse("scanner"), {"code": label_value(ITEM, drill.number)})
        self.assertRedirects(scanned, reverse("instance_card", args=[drill.number]))
        card = self.client.get(scanned.url)
        self.assertContains(card, "Не размещено")
        self.assertContains(card, ">Взять<")
        drill.refresh_from_db()
        self.assertEqual(drill.position, Instance.Position.AWAITING_PLACEMENT)
        self.assertFalse(MovementEvent.objects.exists())

        key = self.client.session[TAKE_SCAN]["key"]
        self.assertEqual(self.client.post(url, {"key": key}).status_code, 302)
        drill.refresh_from_db()
        self.assertEqual(drill.position, Instance.Position.WITH_HOLDER)
        self.assertEqual(drill.holder, self.employee)
        self.assertEqual(drill.position_version, 1)
        event = MovementEvent.objects.get()
        self.assertEqual(event.operation.action, MovementOperation.Action.TAKE)
        self.assertIsNone(event.from_place_id)

    def test_initial_placement_writes_history_once_and_rejects_a_different_place(self):
        drill = self.create_drill()
        url = reverse("initial_placement", args=[drill.number])
        form = {"key": uuid4(), "place": self.first_place.pk}
        self.assertEqual(self.admin.post(url, form).status_code, 302)
        self.assertEqual(self.admin.post(url, form).status_code, 302)
        self.assertEqual(self.admin.post(url, {**form, "place": self.second_place.pk}).status_code, 409)
        self.assertEqual(self.admin.post(url, {**form, "key": uuid4()}).status_code, 409)

        drill.refresh_from_db()
        self.assertEqual(drill.position, Instance.Position.AT_PLACE)
        self.assertEqual(drill.place, self.first_place)
        self.assertEqual(drill.position_version, 1)
        operation = MovementOperation.objects.get()
        self.assertEqual(operation.action, MovementOperation.Action.INITIAL_PLACEMENT)
        self.assertEqual(operation.actor, self.admin_user)
        self.assertEqual(operation.to_place, self.first_place)
        self.assertIsNone(MovementEvent.objects.get(operation=operation).from_place_id)

    def test_print_and_reprint_encode_same_number_without_changing_catalog_or_history(self):
        drill = self.create_drill(FIRST)
        self.admin.post(reverse("initial_placement", args=[drill.number]), {
            "key": uuid4(), "place": self.first_place.pk,
        })

        def ledger():
            return [
                list(model.objects.order_by("pk").values())
                for model in (Instance, Place, MovementOperation, MovementEvent)
            ]

        before = ledger()
        for kind in (ITEM, PLACE):
            page = reverse("print_label", args=[kind, FIRST])
            png = reverse("label_png", args=[kind, FIRST])
            preview = self.admin.get(page)
            self.assertContains(preview, FIRST)
            svg = reverse("label_svg", args=[kind, FIRST])
            label = self.admin.get(svg)
            self.assertEqual(label.headers["Content-Type"], "image/svg+xml")
            self.assertContains(preview, label.content.strip())
            self.assertEqual(self.admin.get(svg).content, label.content)
            for url in (page, svg, png):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.admin.post(url).status_code, 405)
            initial = self.admin.get(png)
            self.assertEqual(initial.headers["Content-Type"], "image/png")
            self.assertEqual(self.admin.get(png).content, initial.content)
            self.assertEqual(read_qr(SimpleUploadedFile("label.png", initial.content)), label_value(kind, FIRST))
        self.assertEqual(ledger(), before)

    def test_svg_preserves_zeroes_and_type_for_matching_item_and_place_numbers(self):
        for number in ("00001234", "10000000", "12345678"):
            self.create_drill(number)
            Place.objects.create(number=number, name="Стеллаж")
            paths = []
            for kind, badge in ((ITEM, "ПРЕДМЕТ"), (PLACE, "МЕСТО")):
                response = self.admin.get(reverse("label_svg", args=[kind, number]))
                svg = ElementTree.fromstring(response.content)
                self.assertEqual((svg.get("width"), svg.get("height")), ("59mm", "50mm"))
                self.assertEqual(
                    [node.text for node in svg.findall(".//{*}text")],
                    [badge, f"ID {number[:4]}", number[4:]],
                )
                paths.append(svg.find(".//{*}path").get("d"))
            self.assertNotEqual(*paths)

    def test_reprinting_lost_item_preserves_label_holder_and_loss_event(self):
        drill = self.create_drill()
        label = reverse("label_svg", args=[ITEM, drill.number])
        original = self.admin.get(label).content
        self.client.post(reverse("scanner"), {"code": label_value(ITEM, drill.number)})
        self.client.post(reverse("take_instance", args=[drill.number]), {"key": self.client.session[TAKE_SCAN]["key"]})
        drill.refresh_from_db()
        self.client.post(reverse("confirm_loss", args=[drill.number]), {
            "key": uuid4(), "position_version": drill.position_version,
        })
        history = list(MovementEvent.objects.order_by("pk").values())
        self.assertEqual(len(history), 2)

        self.assertEqual(self.admin.get(label).content, original)
        drill.refresh_from_db()
        self.assertTrue(drill.is_lost)
        self.assertEqual(drill.holder, self.employee)
        self.assertEqual(list(MovementEvent.objects.order_by("pk").values()), history)
