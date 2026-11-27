from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .deletion import ACTION
from .models import Event, Item, Place, PlaceType


class ItemDeletionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(username="delete-admin", email="delete-admin@example.test",
                                             status=User.Status.ACTIVE, is_staff=True)
        cls.worker = User.objects.create_user(username="delete-worker", email="delete-worker@example.test",
                                              status=User.Status.ACTIVE)
        cls.kind = PlaceType.objects.create(name="Стеллаж")
        cls.place = Place.objects.create(name="Полка", kind=cls.kind)

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse("delete_items")

    def item(self, name="Ошибочная карточка", **kwargs):
        item = Item.objects.create(name=name, **kwargs)
        Event.objects.create(actor=self.admin, item=item, subject=str(item),
                             action="Создание · Карточка предмета")
        return item

    def review(self, *items):
        return self.client.post(self.url, {"items": [i.pk for i in items]})

    def confirm(self, token, **kwargs):
        return self.client.post(self.url, {"stage":"confirm", "token":token, "ack":"yes", **kwargs})

    def test_links_and_single_confirmation(self):
        item = self.item(photo=b"photo")
        href = reverse("item", args=[item.pk])
        self.assertContains(self.client.get(reverse("overview")), f'class="overview-item-link" href="{href}"')
        self.assertContains(self.client.get(href), self.url + f"?item={item.pk}")
        review = self.client.get(self.url, {"item": item.pk})
        self.assertTrue(review.context["allowed"])
        self.assertTrue(Item.objects.filter(pk=item.pk).exists())
        token = review.context["token"]
        self.assertEqual(self.confirm(token, ack="").status_code, 400)
        self.assertTrue(Item.objects.filter(pk=item.pk).exists())
        self.assertRedirects(self.confirm(token), reverse("workspace"), fetch_redirect_response=False)
        self.assertFalse(Item.objects.filter(pk=item.pk).exists())
        self.assertEqual(self.client.get(href).status_code, 404)
        events = Event.objects.filter(subject=str(item))
        self.assertEqual(events.count(), 2)
        self.assertFalse(events.exclude(item=None).exists())
        self.assertTrue(events.filter(action=ACTION, arguments__deleted_public_number=item.public_number).exists())
        self.assertNotContains(self.client.get(reverse("overview")), f'href="{href}"')
        self.assertEqual(self.confirm(token).status_code, 409)

    def test_batch_atomic_and_permissions(self):
        one, two = self.item("Первый"), self.item("Второй")
        protected = self.item("Размещён", place=self.place)
        mixed = self.review(one, protected)
        self.assertFalse(mixed.context["allowed"])
        self.assertTrue(Item.objects.filter(pk=one.pk).exists())
        page = self.client.get(reverse("workspace"), {"layout":"grid"})
        self.assertContains(page, 'id="catalog-select-toggle"')
        self.assertContains(page, 'name="items"')
        token = self.review(one, two).context["token"]
        self.client.force_login(self.worker)
        self.assertEqual(self.confirm(token).status_code, 403)
        self.assertNotContains(self.client.get(reverse("workspace")), 'id="catalog-select-toggle"')
        self.client.force_login(self.admin)
        self.assertRedirects(self.confirm(token), reverse("workspace"), fetch_redirect_response=False)
        self.assertFalse(Item.objects.filter(pk__in=[one.pk, two.pk]).exists())
        self.assertTrue(Item.objects.filter(pk=protected.pk).exists())

    def test_changed_and_used_item_rejected(self):
        one, two = self.item("Первый"), self.item("Второй")
        token = self.review(one, two).context["token"]
        Item.objects.filter(pk=two.pk).update(catalog_revision=1)
        self.assertEqual(self.confirm(token).status_code, 409)
        self.assertEqual(Item.objects.filter(pk__in=[one.pk, two.pk]).count(), 2)
        Event.objects.create(actor=self.admin, item=one, subject=str(one), action="Переместить")
        self.assertFalse(self.review(one).context["allowed"])

    def test_deleted_number_is_not_reissued(self):
        item = self.item(public_number=12345)
        self.confirm(self.review(item).context["token"])
        with patch("inventory.models.secrets.randbelow", side_effect=[12345, 12346]):
            replacement = Item.objects.create(name="Новый")
        self.assertEqual(replacement.public_number, 12346)
