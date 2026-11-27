from io import BytesIO

from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image

from accounts.models import User
from .models import Category, Event, Incident, Item, Place, PlaceType


class IndigoCatalogOverviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            username="catalog-worker", email="catalog-worker@example.test", status=User.Status.ACTIVE
        )
        cls.manager = User.objects.create_user(
            username="catalog-manager", email="catalog-manager@example.test",
            status=User.Status.ACTIVE, is_staff=True
        )
        cls.waiting = User.objects.create_user(
            username="catalog-waiting", email="catalog-waiting@example.test", status=User.Status.WAITING
        )
        kind = PlaceType.objects.create(name="Полка")
        place = Place.objects.create(name="Полка А", kind=kind)
        cls.category = Category.objects.create(name="Инструменты")
        buf = BytesIO()
        Image.new("RGB", (600, 300), "red").save(buf, "JPEG")
        cls.ready = Item.objects.create(name="Дрель", place=place, category=cls.category, photo=buf.getvalue())
        cls.missing = Item.objects.create(name="Ключ", place=place, missing=True)
        cls.unplaced = Item.objects.create(name="Молоток")
        cls.archived = Item.objects.create(name="Архивный предмет", archived=True)
        cls.event = Event.objects.create(actor=cls.worker, item=cls.missing, action="Не найден", subject=str(cls.missing))
        Incident.objects.create(event=cls.event, kind=Incident.Kind.MISSING)

    def setUp(self):
        self.client.force_login(self.worker)

    def test_catalog_statuses_and_thumbnails(self):
        response = self.client.get(reverse("workspace"))
        self.assertContains(response, 'class="item-row-title"')
        self.assertContains(response, "Доступен")
        self.assertContains(response, "Не найден")
        self.assertContains(response, "Не размещён")
        self.assertContains(response, reverse("thumbnail", args=[self.ready.pk]))
        self.assertNotContains(response, reverse("thumbnail", args=[self.missing.pk]))
        self.assertNotContains(response, str(self.archived))

    def test_catalog_sort_and_layout_keep_filters(self):
        response = self.client.get(reverse("workspace"), {"sort": "number", "layout": "grid", "state": "available"})
        self.assertEqual(response.context["sort"], "number")
        self.assertEqual(response.context["layout"], "grid")
        self.assertTrue(response.context["filters_active"])
        self.assertEqual(list(response.context["items"]), [self.ready])
        self.assertContains(response, "item-grid-view")
        response = self.client.get(reverse("workspace"), {"sort": "number"})
        numbers = [obj.public_number for obj in response.context["items"]]
        self.assertEqual(numbers, sorted(numbers))

    def test_thumbnail_size_and_permissions(self):
        url = reverse("thumbnail", args=[self.ready.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        with Image.open(BytesIO(response.content)) as image:
            self.assertEqual(image.size, (180, 90))
        self.assertEqual(self.client.get(reverse("thumbnail", args=[self.missing.pk])).status_code, 404)
        self.assertEqual(Client().get(url).status_code, 302)
        self.client.force_login(self.waiting)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_overview_is_manager_only_and_uses_database_counts(self):
        url = reverse("overview")
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertNotContains(self.client.get(reverse("workspace")), f'href="{url}"')
        self.client.force_login(self.manager)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["counts"], {
            "total": 3, "available": 1, "busy": 0, "problems": 1,
            "employees": 3, "waiting": 1,
        })
        self.assertEqual(list(response.context["recent_events"]), [self.event])
        self.assertContains(response, "Обзор мастерской")
        self.manager.finish_required = True
        self.manager.save(update_fields=["finish_required"])
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_cards_do_not_repeat_context_or_scanner_action(self):
        response = self.client.get(reverse("item", args=[self.ready.pk]), HTTP_ACCEPT_LANGUAGE="ru")
        scanner_url = reverse("scanner") + f"?item={self.ready.pk}"
        self.assertContains(response, f'href="{scanner_url}"', count=1)
        response = self.client.get(reverse("item", args=[self.missing.pk]), HTTP_ACCEPT_LANGUAGE="ru")
        self.assertContains(response, "Сканировать для сообщения о проблеме")
        response = self.client.get(reverse("place", args=[self.ready.place_id]), HTTP_ACCEPT_LANGUAGE="ru")
        self.assertNotContains(response, "Зарегистрирован в месте")
        self.assertContains(response, self.ready.printed_number)
        response = self.client.get(reverse("workspace"), HTTP_ACCEPT_LANGUAGE="ru")
        self.assertContains(response, "Зарегистрирован в месте")
        self.assertNotContains(response, "<small>Место не назначено</small>")
