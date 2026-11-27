from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from accounts.models import User
from .models import Category, Event, Item, Place, PlaceType


class RecordEditorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(username="editor-admin", email="editor-admin@example.test",
                                               status=User.Status.ACTIVE, is_staff=True)
        cls.worker = User.objects.create_user(username="editor-worker", email="editor-worker@example.test",
                                              status=User.Status.ACTIVE)
        cls.kind = PlaceType.objects.create(name="Стеллаж")
        cls.place = Place.objects.create(name="Полка 1", kind=cls.kind)
        cls.category = Category.objects.create(name="Инструменты")

    def setUp(self):
        self.client.force_login(self.manager)

    def item_data(self, **changes):
        return {"name": "Дрель", "kind": "single", "category": self.category.pk,
                "description": "Описание", "mode": "any", "revision": 0, **changes}

    def photo(self):
        buf = BytesIO()
        Image.new("RGB", (32, 32), "white").save(buf, format="JPEG")
        return SimpleUploadedFile("photo.jpg", buf.getvalue(), content_type="image/jpeg")

    def test_shared_editor_defaults_and_permissions(self):
        for route in ("new_item", "new_place", "batch_create"):
            response = self.client.get(reverse(route), HTTP_ACCEPT_LANGUAGE="en")
            self.assertContains(response, 'id="record-editor"')
            self.assertContains(response, "Basic details")
            self.assertContains(response, "Identification")
            self.assertContains(response, "record-editor.js")
        response = self.client.get(reverse("new_item"))
        self.assertEqual(response.context["form"]["mode"].value(), "any")
        self.assertContains(response, 'name="types"')
        self.assertContains(response, 'name="places"')
        response = self.client.get(reverse("new_place"))
        self.assertContains(response, 'id="existing-place-type"')
        self.assertContains(response, 'name="type_name"')
        self.client.force_login(self.worker)
        for route in ("new_item", "new_place", "batch_create"):
            self.assertEqual(self.client.get(reverse(route)).status_code, 403)

    def test_restricted_item_and_unchanged_id_and_location(self):
        url = reverse("new_item")
        invalid = self.client.post(url, self.item_data(mode="selected"))
        self.assertContains(invalid, "Выберите хотя бы один тип или одно место.")
        self.assertFalse(Item.objects.filter(name="Дрель").exists())
        response = self.client.post(url, self.item_data(mode="selected", types=[self.kind.pk], picture=self.photo()))
        self.assertEqual(response.status_code, 302)
        item = Item.objects.get(name="Дрель")
        self.assertFalse(item.unrestricted)
        self.assertEqual(list(item.allowed_types.all()), [self.kind])
        self.assertIsNone(item.place_id)
        self.assertIsNotNone(item.photo)
        item.place = self.place
        item.save(update_fields=["place"])
        number = item.public_number
        response = self.client.post(reverse("edit_item", args=[item.pk]),
                                    self.item_data(name="Дрель 2", revision=item.catalog_revision, remove_photo="on"))
        self.assertEqual(response.status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.public_number, number)
        self.assertEqual(item.place_id, self.place.pk)
        self.assertIsNone(item.photo)
        self.assertTrue(item.unrestricted)
        self.assertFalse(item.allowed_types.exists())

    def test_existing_and_new_location_type_and_immutable_purpose(self):
        url = reverse("new_place")
        response = self.client.post(url, {"name":"Полка 2", "type_name":self.kind.name, "description":""})
        self.assertEqual(response.status_code, 302)
        place = Place.objects.get(name="Полка 2")
        self.assertEqual(place.kind_id, self.kind.pk)
        number = place.public_number
        response = self.client.post(reverse("edit_place", args=[place.pk]),
                                    {"name":"Ящик", "type_name":"Ящик", "is_zone":"on", "description":""})
        self.assertEqual(response.status_code, 302)
        place.refresh_from_db()
        self.assertEqual(place.kind.name, "Ящик")
        self.assertEqual(place.public_number, number)
        self.assertFalse(place.is_zone)

    def test_duplicate_can_keep_or_omit_photo(self):
        source = Item.objects.create(name="Источник", photo=self.photo().read())
        url = reverse("batch_create") + f"?copy={source.pk}"
        for omit in (False, True):
            data = self.item_data(name=f"Копия {omit}", quantity=1)
            data["batch_token"] = self.client.get(url).context["batch_token"]
            if omit:
                data["remove_photo"] = "on"
            response = self.client.post(url, data)
            self.assertEqual(response.status_code, 302)
            copy = Item.objects.get(name=data["name"])
            self.assertNotEqual(copy.public_number, source.public_number)
            self.assertEqual(bool(copy.photo), not omit)
            self.assertTrue(Event.objects.filter(item=copy, actor=self.manager).exists())
