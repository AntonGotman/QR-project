from io import BytesIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from accounts.access import grant_employee_permissions
from accounts.testing import create_approved_profile
from movements.scan import TAKE_SCAN
from photos import MAX_BYTES, oriented_photo

from .labels import ITEM, PLACE, label_value
from .models import CardEdit, CardPhoto, Instance, Place
from .test_editing import administrator


def upload(color="blue", size=(400, 300), orientation=1, fmt="JPEG"):
    buffer = BytesIO()
    exif = Image.Exif()
    exif[274] = orientation
    exif[315] = "Private author"
    exif[34853] = {1: "N", 3: "W"}
    Image.new("RGB", size, color).save(buffer, format=fmt, exif=exif)
    return SimpleUploadedFile("test.jpg", buffer.getvalue(), content_type="image/jpeg")


class CardPhotoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = administrator("photo-admin")
        cls.employee = get_user_model().objects.create_user(username="photo-worker")
        create_approved_profile(cls.employee)
        grant_employee_permissions(cls.employee)
        cls.number = "00000001"
        cls.place = Place.objects.create(name="Полка", number=cls.number)
        cls.item = Instance.objects.create(name="Дрель", number=cls.number, place=cls.place, icon="tool")

    def setUp(self):
        self.client.force_login(self.admin)
        self.worker = Client()
        self.worker.force_login(self.employee)
        self.edit = reverse("edit_instance", args=[self.number])
        self.card = reverse("instance_card", args=[self.number])

    def test_crop_keeps_center_and_discards_both_edges(self):
        for size, box in [((80, 40), (20, 0, 60, 40)), ((40, 80), (0, 20, 40, 60))]:
            source = Image.new("RGB", size, "red")
            source.paste("blue", box)
            buffer = BytesIO()
            source.save(buffer, format="PNG")
            result = oriented_photo(SimpleUploadedFile("sample.png", buffer.getvalue()))
            self.assertEqual(result.size, (40, 40))
            self.assertEqual(result.getcolors(), [(1600, (0, 0, 255))])

    def test_create_orients_portrait_strips_metadata_and_limits_both_sizes(self):
        for route, model in (("create_instance", Instance), ("create_place", Place)):
            response = self.client.post(reverse(route), {
                "name": "Новое", "photo_file": upload(size=(2400, 360), orientation=6),
            })
            self.assertEqual(response.status_code, 302)
            photo = model.objects.get(name="Новое").photo
            for data, size in ((photo.image, (360, 360)), (photo.thumbnail, (180, 180))):
                with Image.open(BytesIO(data)) as decoded:
                    self.assertEqual(decoded.format, "WEBP")
                    self.assertEqual(decoded.size, size)
                    self.assertFalse(decoded.getexif())
                    self.assertFalse(decoded.info.keys() & {"exif", "xmp", "icc_profile"})

    def test_invalid_upload_or_failed_save_preserves_previous_photo_and_record(self):
        self.client.post(self.edit, {"version": 0, "name": "Дрель", "photo_file": upload()})
        before = CardPhoto.objects.values().get()
        for photo in (
            SimpleUploadedFile("fake.png", b"bad", content_type="image/png"),
            SimpleUploadedFile("huge.jpg", b"x" * (MAX_BYTES + 1)),
            upload(size=(4001, 4000)), upload(fmt="GIF"),
        ):
            response = self.client.post(self.edit, {"version": 1, "name": "Другая", "photo_file": photo})
            self.assertIn("photo_file", response.context["form"].errors)
        with patch.object(CardEdit, "save", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.client.post(self.edit, {"version": 1, "name": "Другая", "photo_file": upload("red")})
        self.assertEqual(CardPhoto.objects.values().get(), before)
        self.item.refresh_from_db()
        self.assertEqual(self.item.name, "Дрель")
        self.assertEqual(self.item.description_version, 1)
        self.assertEqual(CardEdit.objects.count(), 1)

    def test_replacement_revokes_old_url_text_edits_keep_photo_and_removal_restores_icon(self):
        for route, record in (("edit_instance", self.item), ("edit_place", self.place)):
            url = reverse(route, args=[record.number])
            data = {"name": record.name}
            self.client.post(url, {**data, "version": 0, "photo_file": upload()})
            record.refresh_from_db()
            old_id = record.photo.pk
            self.client.post(url, {**data, "version": 1, "description": "Синий"})
            record.refresh_from_db()
            self.assertEqual(record.photo.pk, old_id)
            self.client.post(url, {**data, "version": 2, "photo_file": upload("red", fmt="PNG")})
            record.refresh_from_db()
            self.assertNotEqual(record.photo.pk, old_id)
            for view in ("card_photo", "card_thumbnail"):
                self.assertEqual(self.worker.get(reverse(view, args=[old_id])).status_code, 404)
            stale = self.client.post(url, {**data, "version": 2, "remove_photo": "on"})
            self.assertEqual(stale.status_code, 409)
            self.assertTrue(CardPhoto.objects.filter(pk=record.photo.pk).exists())
            self.client.post(url, {**data, "version": 3, "remove_photo": "on"})
            changes = [change for edit in record.edits.all() for change in edit.changes if change["field"] == "Фотография"]
            self.assertEqual([change["after"] for change in changes], ["Удалена", "Заменена", "Добавлена"])
            self.assertNotIn("test.jpg", str(changes))
        self.assertFalse(CardPhoto.objects.exists())
        self.assertContains(self.worker.get(reverse("employee_catalog")), "icons.svg#tool")

    def test_photo_and_thumbnail_require_current_access_to_cards(self):
        photo = CardPhoto.objects.create(instance=self.item, image=b"full", thumbnail=b"small")
        for route, body in (("card_photo", b"full"), ("card_thumbnail", b"small")):
            url = reverse(route, args=[photo.pk])
            self.assertEqual(Client().get(url).status_code, 302)
            for client in (self.client, self.worker):
                response = client.get(url)
                self.assertEqual(response.content, body)
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertEqual(response.headers["Content-Type"], "image/webp")
        self.employee.user_permissions.clear()
        for route in ("card_photo", "card_thumbnail"):
            self.assertEqual(self.worker.get(reverse(route, args=[photo.pk])).status_code, 403)
        self.assertEqual(self.worker.post(self.edit, {"photo_file": upload()}).status_code, 403)

    def test_catalogue_queries_only_ids_and_loads_thumbnails(self):
        for owner in ({"instance": self.item}, {"place": self.place}):
            CardPhoto.objects.create(**owner, image=b"full", thumbnail=b"small")
        with CaptureQueriesContext(connection) as queries:
            response = self.worker.get(reverse("employee_catalog"))
        self.assertContains(response, "/thumb/", count=2)
        for query in queries:
            self.assertNotIn("`catalog_cardphoto`.`image`", query["sql"])
            self.assertNotIn("`catalog_cardphoto`.`thumbnail`", query["sql"])

    def test_issue_hides_old_location_and_return_uses_new_place_photo(self):
        second = Place.objects.create(number="00000002", name="Шкаф")
        first_photo, second_photo = [
            CardPhoto.objects.create(place=place, image=b"full", thumbnail=b"small") for place in (self.place, second)
        ]
        first_url = reverse("card_thumbnail", args=[first_photo.pk])
        second_url = reverse("card_thumbnail", args=[second_photo.pk])
        self.assertContains(self.worker.get(self.card), first_url)
        code = label_value(ITEM, self.number)
        self.worker.post(reverse("scanner"), {"code": code})
        self.worker.post(reverse("take_instance", args=[self.number]), {"key": self.worker.session[TAKE_SCAN]["key"]})
        self.assertNotContains(self.worker.get(self.card), first_url)
        start = self.worker.post(reverse("start_return", args=[self.number]))
        self.worker.post(start.url, {"code": label_value(PLACE, second.number)})
        self.worker.post(start.url, {"code": code})
        result = self.worker.post(start.url + "confirm/", {"place": second.number})
        self.assertRedirects(result, self.card)
        card = self.worker.get(self.card)
        self.assertNotContains(card, first_url)
        self.assertContains(card, second_url)
