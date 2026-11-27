from io import BytesIO

import qrcode
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image, ImageOps

from accounts.models import User
from .labels import label_url
from .scan_photos import MAX_PHOTO_BYTES
from .tests import user


def upload(image, fmt):
    stream = BytesIO()
    image.save(stream, format=fmt)
    return SimpleUploadedFile("camera." + fmt.lower(), stream.getvalue())


class ScanPhotoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.employee = user("camera")
        cls.url = reverse("scan_photo")

    def setUp(self):
        self.client.force_login(self.employee)

    def test_recognises_one_rotated_label_in_a_phone_photo(self):
        code = label_url("employee", self.employee.us)
        label = qrcode.make(code, box_size=4).convert("RGB").rotate(19, expand=True, fillcolor="white")
        image = Image.new("RGB", (4032, 3024), "white")
        image.paste(label, (65, 140))
        for fmt in ("JPEG", "PNG", "WEBP", "HEIF"):
            with self.subTest(fmt=fmt):
                result = self.client.post(self.url, {"photo": upload(image, fmt)})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json(), {"code": code})

    def test_requires_one_readable_qr(self):
        image = Image.new("RGB", (800, 400), "white")
        empty = self.client.post(self.url, {"photo": upload(image, "JPEG")})
        self.assertEqual(empty.status_code, 400)
        self.assertIn("не найден", empty.json()["error"])
        for index in range(2):
            code = qrcode.make(f"label-{index}", box_size=5).convert("RGB")
            image.paste(code, (index * 400 + 40, 30))
        multiple = self.client.post(self.url, {"photo": upload(image, "PNG")})
        self.assertEqual(multiple.status_code, 400)
        self.assertIn("несколько", multiple.json()["error"])

    def test_transparent_png_label(self):
        mask = qrcode.make("transparent").convert("L")
        image = Image.new("RGBA", mask.size, "black")
        image.putalpha(ImageOps.invert(mask))
        result = self.client.post(self.url, {"photo": upload(image, "PNG")})
        self.assertEqual(result.json(), {"code": "transparent"})

    def test_rejects_missing_invalid_and_oversized_uploads(self):
        for photo in (
            None,
            SimpleUploadedFile("fake.jpg", b"invalid"),
            SimpleUploadedFile("large.jpg", b"x" * (MAX_PHOTO_BYTES + 1)),
            upload(Image.new("1", (8000, 6500)), "PNG"),
        ):
            with self.subTest(name=getattr(photo, "name", None)):
                result = self.client.post(self.url, {"photo": photo} if photo else {})
                self.assertEqual(result.status_code, 400)
                self.assertIn("error", result.json())

    def test_requires_active_account_post_and_csrf(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(Client().post(self.url).status_code, 302)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.employee)
        self.assertEqual(csrf.post(self.url).status_code, 403)
        User.objects.filter(pk=self.employee.pk).update(status=User.Status.BLOCKED)
        self.assertEqual(self.client.post(self.url).status_code, 403)
