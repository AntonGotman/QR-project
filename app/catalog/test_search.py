from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.access import grant_employee_permissions
from accounts.models import AccessProfile
from accounts.testing import create_approved_profile
from movements.models import MovementEvent, MovementOperation
from movements.scan import TAKE_SCAN

from .labels import ITEM, label_value
from .models import INSPECTION_DESK_NAME, Instance, Place


class EmployeeCatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.employee = users.create_user(username="operator")
        create_approved_profile(cls.employee)
        grant_employee_permissions(cls.employee)
        cls.place = Place.objects.create(name="Стеллаж Север-2", number="00002345")
        cls.other_place = Place.objects.create(name="Шкаф М-234", number="00000002")
        cls.free = Instance.objects.create(name="Дрель Север", number="12345678", place=cls.place)
        cls.issued = Instance.objects.create(
            name=cls.free.name, number="00000234", holder=cls.employee, position=Instance.Position.WITH_HOLDER,
        )
        cls.named = Instance.objects.create(name="Набор М-234", number="00000003", place=cls.other_place)

    def setUp(self):
        self.client.force_login(self.employee)
        self.url = reverse("employee_catalog")

    def results(self, **filters):
        response = self.client.get(self.url, filters)
        self.assertEqual(response.status_code, 200)
        return set(response.context["instances"]), set(response.context["places"])

    def test_substrings_match_complete_numbers_and_names(self):
        self.assertEqual(
            self.results(q="234"), ({self.free, self.issued, self.named}, {self.place, self.other_place}),
        )
        self.assertEqual(self.results(q="00000234"), ({self.issued}, set()))
        self.assertEqual(self.results(q="СЕВ 456"), ({self.free}, set()))
        self.assertEqual(self.results(q="др-сев"), ({self.free, self.issued}, set()))
        self.assertEqual(self.results(q="набор—м‑234"), ({self.named}, set()))

    def test_returns_all_matches_without_cutoff(self):
        Instance.objects.bulk_create([
            Instance(name="Насадка", number=f"{index:08d}", place=self.place) for index in range(1000, 1100)
        ])
        instances, places = self.results(q="насад")
        self.assertEqual(len(instances), 100)
        self.assertFalse(places)

    def test_filter_and_status_use_same_available_positions(self):
        awaiting = Instance.objects.create(
            name="Новая", number="00000004", position=Instance.Position.AWAITING_PLACEMENT,
        )
        released = Instance.objects.create(name="После проверки", number="00000005", position=Instance.Position.RELEASED)
        desk = Place.objects.create(name=INSPECTION_DESK_NAME, number="00000006", inspection_desk=True)
        for number, position in (("00000006", Instance.Position.UNDER_INSPECTION),
                                 ("00000007", Instance.Position.CHECK_FAILED)):
            Instance.objects.create(name="На столе", number=number, place=desk, position=position)
        Instance.objects.create(
            name="Потерян", number="00000008", position=Instance.Position.WITH_HOLDER,
            holder=self.employee, is_lost=True,
        )
        available, _ = self.results(availability="available")
        blocked, _ = self.results(availability="unavailable")
        self.assertEqual(available, {self.free, self.named, awaiting, released})
        self.assertEqual(blocked, set(Instance.objects.all()) - available)
        self.assertTrue(all(item.is_available for item in available))
        self.assertFalse(any(item.is_available for item in blocked))
        self.assertEqual(self.results(availability="available", place=self.place.number), ({self.free}, {self.place}))

    def test_navigation_preserves_filters_without_changing_ledger_or_scan(self):
        scanned = self.client.post(reverse("scanner"), {"code": label_value(ITEM, self.free.number)})
        scan = self.client.session[TAKE_SCAN]
        filters = {"q": "др-сев", "availability": "available", "place": self.place.number}
        origin = {"from_catalog": "1", **filters}
        card_url = reverse("instance_card", args=[self.free.number], query=origin)
        place_url = reverse("place_register", args=[self.place.number], query=origin)
        back_url = reverse("employee_catalog", query=filters)
        before = list(Instance.objects.order_by("pk").values())
        self.assertContains(self.client.get(back_url), card_url.replace("&", "&amp;"))
        card = self.client.get(card_url)
        self.assertContains(card, place_url.replace("&", "&amp;"))
        self.assertContains(card, back_url.replace("&", "&amp;"))
        self.assertNotContains(card, ">Взять<")
        self.assertContains(self.client.get(place_url), back_url.replace("&", "&amp;"))
        self.assertContains(self.client.get(scanned.url), ">Взять<")
        self.assertEqual(self.client.session[TAKE_SCAN], scan)
        self.assertEqual(list(Instance.objects.order_by("pk").values()), before)
        self.assertFalse(MovementOperation.objects.exists())
        self.assertFalse(MovementEvent.objects.exists())

    def test_empty_catalog_and_no_results_are_distinct(self):
        self.assertContains(self.client.get(self.url, {"q": "несуществующее"}), "Ничего не найдено")
        Instance.objects.all().delete()
        Place.objects.all().delete()
        self.assertContains(self.client.get(self.url), "Каталог пуст")
        self.assertContains(self.client.get(self.url, {"place": "00000099"}), "Проверьте запрос и фильтры")

    def test_direct_access_respects_role_and_approval(self):
        pages = (self.url, reverse("instance_card", args=[self.free.number]),
                 reverse("place_register", args=[self.place.number]))
        client = Client()
        users = get_user_model().objects
        pending = users.create_user(username="pending")
        profile = AccessProfile.objects.create(user=pending, email="pending@example.test")
        grant_employee_permissions(pending)
        administrator = users.create_user(username="owner")
        admin_profile = create_approved_profile(administrator)
        admin_profile.role = AccessProfile.Role.ADMINISTRATOR
        admin_profile.save(update_fields=["role"])

        for page in pages:
            self.assertEqual(client.get(page).status_code, 302)
        for actor in (pending, administrator):
            client.force_login(actor)
            for page in pages:
                self.assertEqual(client.get(page).status_code, 403)
        profile.email_verified_at = timezone.now()
        profile.save(update_fields=["email_verified_at"])
        client.force_login(pending)
        for page in pages:
            self.assertEqual(client.get(page).status_code, 403)
            self.assertEqual(self.client.get(page).status_code, 200)
        self.assertEqual(self.client.post(self.url).status_code, 405)

        pending.user_permissions.remove(Permission.objects.get(content_type__app_label="catalog", codename="take_instance"))
        pending.refresh_from_db()
        profile.approved_at = timezone.now()
        profile.approved_by = administrator
        profile.save(update_fields=["approved_at", "approved_by"])
        client.force_login(pending)
        for page in pages:
            self.assertEqual(client.get(page).status_code, 200)
        self.assertEqual(client.post(reverse("take_instance", args=[self.free.number])).status_code, 403)
        users.filter(pk=pending.pk).update(is_active=False)
        self.assertEqual(client.get(self.url).status_code, 302)

        client.force_login(administrator)
        for route in ("catalog", "create_place", "create_instance"):
            url = reverse(route)
            self.assertEqual(client.get(url).status_code, 200)
            self.assertEqual(self.client.get(url).status_code, 403)
