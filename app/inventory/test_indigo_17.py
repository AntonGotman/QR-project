from io import BytesIO
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook
from accounts.models import User
from .models import Item, Place, PlaceType, Event


class Indigo17Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(username="indigo17-admin", email="i17-admin@example.test", full_name="Manager", status=User.Status.ACTIVE, is_staff=True)
        cls.worker = User.objects.create_user(username="indigo17-worker", email="i17-worker@example.test", full_name="Worker", status=User.Status.ACTIVE)
        kind = PlaceType.objects.create(name="Стеллаж")
        cls.place = Place.objects.create(name="Полка", kind=kind, public_number=5000000042)
        cls.first = Item.objects.create(name="Дрель Bosch", description="Аккумулятор и зарядное устройство", public_number=4287510042)
        cls.second = Item.objects.create(name="Комплект", public_number=4287520042)

    def test_suffix_words_description_and_favorites(self):
        self.client.force_login(self.worker)
        page = self.client.get(reverse("workspace"), {"q": "0042"})
        self.assertCountEqual(page.context["items"], [self.first, self.second])
        self.assertEqual(list(page.context["locations"]), [self.place])
        self.assertEqual(page.context["result_count"], 3)
        page = self.client.get(reverse("workspace"), {"q": "Bosch Дрель"})
        self.assertEqual(list(page.context["items"]), [self.first])
        page = self.client.get(reverse("workspace"), {"q": "зарядное аккумулятор"})
        self.assertEqual(list(page.context["items"]), [self.first])
        page = self.client.get(reverse("workspace"), {"q": "Дрелль"})
        self.assertTrue(page.context["approximate"])
        self.assertEqual(list(page.context["items"]), [self.first])
        result = self.client.get(reverse("favorites"), {"ids": f"item:{self.first.pk},place:{self.place.pk}"})
        self.assertEqual(len(result.json()), 2)
        self.first.archived = True
        self.first.save(update_fields=["archived"])
        self.assertEqual(len(self.client.get(reverse("favorites"), {"ids": f"item:{self.first.pk},place:{self.place.pk}"}).json()), 1)
        self.assertEqual(self.client.get(reverse("batch_create")).status_code, 403)
        self.assertEqual(self.client.get(reverse("journal")).status_code, 403)

    def test_batch_is_idempotent_and_has_unique_labels(self):
        self.client.force_login(self.manager)
        url = reverse("batch_create")
        data = {"batch_token": self.client.get(url).context["batch_token"], "name": "Партия", "kind": "single", "quantity": 3, "mode": "any", "revision": 0}
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        records = Item.objects.filter(name="Партия")
        self.assertEqual(records.count(), 3)
        self.assertEqual(records.values("public_number").distinct().count(), 3)
        self.assertFalse(records.exclude(place=None, holder=None).exists())
        self.assertEqual(Event.objects.filter(item__in=records).count(), 3)
        self.assertEqual(self.client.post(url, data).url, response.url)
        self.assertEqual(records.count(), 3)
        self.assertContains(self.client.get(response.url), 'class="paper-label paper-label--item"', count=3)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(response.url).status_code, 403)

    def test_import_and_journal_export(self):
        self.client.force_login(self.manager)
        url = reverse("batch_import")
        book = Workbook()
        book.active.append(["name", "quantity", "kind", "category", "description"])
        book.active.append(["Импорт", 2, "single", "", ""])
        buf = BytesIO()
        book.save(buf)
        data = {"batch_token": self.client.get(url).context["batch_token"], "file": SimpleUploadedFile("import.xlsx", buf.getvalue())}
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(Item.objects.filter(name="Импорт").count(), 2)
        for i in range(41):
            Event.objects.create(actor=self.worker, item=self.first, subject=str(self.first), action="Test", reason="=1+1")
        journal = reverse("journal")
        result = self.client.get(journal, {"action": "Test", "actor": self.worker.us})
        self.assertEqual(result.context["page"].paginator.count, 41)
        self.assertEqual(len(result.context["events"]), 40)
        csv = self.client.get(journal, {"action": "Test", "export": "csv"})
        self.assertEqual(csv.status_code, 200)
        self.assertIn("'=1+1", csv.content.decode("utf-8-sig"))

    def test_journal_fields_have_explicit_labels_and_preserve_filter_values(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("journal"), {
            "q": "test", "actor": "Manager", "item": "0042",
            "start": "2026-11-01", "end": "2026-11-28",
        })
        self.assertEqual(response.status_code, 200)
        for field in ("q", "actor", "item", "action", "start", "end"):
            self.assertContains(response, f'for="journal-{field}"')
            self.assertContains(response, f'id="journal-{field}"', count=1)
        self.assertContains(response, 'class="journal-filter-fields"')
        self.assertContains(response, 'name="item" value="0042"')
        self.assertContains(response, 'name="start" value="2026-11-01"')
