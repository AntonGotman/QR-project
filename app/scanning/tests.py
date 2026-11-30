from io import BytesIO

import qrcode
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.testing import create_approved_profile
from catalog.models import Instance, Place


@override_settings(QR_ORIGIN="https://qrtrail-a.example")
class IdentifyDrillTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.employee = get_user_model().objects.create_user(username="approved-employee")
        create_approved_profile(cls.employee)
        cls.employee.user_permissions.add(
            Permission.objects.get(content_type__app_label="catalog", codename="view_instance")
        )
        cls.pending = get_user_model().objects.create_user(username="pending-employee")

        for number, place_name in (("00000001", "Стеллаж А"), ("00000002", "Стеллаж Б")):
            place = Place.objects.create(number=number, name=place_name)
            Instance.objects.create(number=number, name="Дрель", place=place)

    def setUp(self):
        self.scanner = reverse("scanner")
        self.client.force_login(self.employee)

    def test_item_labels_open_distinct_cards_and_repeated_scan_preserves_catalog(self):
        before = list(Instance.objects.order_by("number").values())
        for number, place in (
            ("00000001", "Стеллаж А"),
            ("00000002", "Стеллаж Б"),
            ("00000001", "Стеллаж А"),
        ):
            with self.subTest(number=number):
                card = reverse("instance_card", args=[number])
                response = self.client.post(
                    self.scanner, {"code": f"https://qrtrail-a.example/q/item/{number}/"}
                )
                self.assertRedirects(response, card)
                detail = self.client.get(card)
                self.assertContains(detail, "<h1>Дрель</h1>", html=True)
                self.assertContains(detail, number)
                self.assertContains(detail, place)
        self.assertEqual(list(Instance.objects.order_by("number").values()), before)

    def test_place_label_with_existing_item_number_keeps_scanner_open(self):
        response = self.client.post(
            self.scanner, {"code": "https://qrtrail-a.example/q/place/00000001/"}
        )
        self.assertContains(response, "Это метка места.")
        self.assertContains(response, "Выбрать файл")

    def test_foreign_label_with_existing_item_number_keeps_scanner_open(self):
        response = self.client.post(
            self.scanner, {"code": "https://qrtrail-b.example/q/item/00000001/"}
        )
        self.assertContains(response, "Метка другой установки.")

    def test_server_photo_fallback_checks_foreign_label(self):
        image = BytesIO()
        qrcode.make("https://qrtrail-b.example/q/item/00000001/").save(image, format="PNG")
        photo = SimpleUploadedFile("foreign.png", image.getvalue(), content_type="image/png")

        response = self.client.post(self.scanner, {"photo": photo})

        self.assertContains(response, "Метка другой установки.")

    def test_server_photo_with_two_qrs_rejects_both(self):
        labels = [
            qrcode.make(f"https://qrtrail-a.example/q/item/{number}/").get_image()
            for number in ("00000001", "00000002")
        ]
        width, height = labels[0].size
        image = Image.new("L", (width * 2, height), "white")
        for index, label in enumerate(labels):
            image.paste(label.convert("L"), (index * width, 0))
        png = BytesIO()
        image.save(png, format="PNG")
        photo = SimpleUploadedFile("two-qrs.png", png.getvalue(), content_type="image/png")

        response = self.client.post(self.scanner, {"photo": photo})

        self.assertContains(response, "Обрежьте фото или снимите метку заново.")

    def test_invalid_labels_keep_scanner_open(self):
        for code in (
            "00000001",
            "http://qrtrail-a.example/q/item/00000001/",
            "https://qrtrail-a.example@qrtrail-b.example/q/item/00000001/",
            "https://qrtrail-a.example/q/item/00000001/?next=https://qrtrail-b.example",
            "https://qrtrail-a.example/q/item/%300000001/",
            "https://qrtrail-a.example/q/item/1/",
            "https://qrtrail-a.example/q/item/00000001/\n",
        ):
            with self.subTest(code=code):
                response = self.client.post(self.scanner, {"code": code})
                self.assertContains(response, "Этот QR-код не похож на метку QRTrail.")

    def test_well_formed_unknown_item_number_has_missing_item_hint(self):
        response = self.client.post(
            self.scanner, {"code": "https://qrtrail-a.example/q/item/99999999/"}
        )
        self.assertContains(response, "Предмет с таким номером не найден.")

    def test_scanner_and_direct_card_are_closed_to_unapproved_employee(self):
        self.client.force_login(self.pending)

        self.assertEqual(self.client.get(self.scanner).status_code, 403)
        self.assertEqual(self.client.post(self.scanner, {"code": "anything"}).status_code, 403)
        card = reverse("instance_card", args=["00000001"])
        self.assertEqual(self.client.get(card).status_code, 403)

    def test_scanner_requires_a_session_and_post_requires_csrf(self):
        client = Client(enforce_csrf_checks=True)
        self.assertRedirects(client.get(self.scanner), f"{reverse('login')}?next={self.scanner}")

        client.force_login(self.employee)
        self.assertEqual(client.post(self.scanner, {"code": "anything"}).status_code, 403)
