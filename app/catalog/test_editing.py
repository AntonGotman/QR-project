from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.models import AccessProfile
from accounts.testing import create_approved_profile
from movements.models import MovementEvent
from movements.scan import TAKE_SCAN

from .labels import ITEM, PLACE, label_value, read_label
from .models import CardEdit, Instance, Place


def administrator(username):
    user = get_user_model().objects.create_user(username=username)
    profile = create_approved_profile(user)
    profile.role = AccessProfile.Role.ADMINISTRATOR
    profile.save()
    return user


class CardEditingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = administrator("admin-a")
        cls.other = administrator("admin-b")
        cls.employee = get_user_model().objects.create_user(username="employee")
        create_approved_profile(cls.employee)
        grant_employee_permissions(cls.employee)
        cls.number = "00000001"
        cls.place = Place.objects.create(name="Стеллаж", number=cls.number)
        cls.drill = Instance.objects.create(name="Дрель", number=cls.number, place=cls.place)

    def setUp(self):
        self.client.force_login(self.admin)
        self.worker = Client()
        self.worker.force_login(self.employee)
        self.item_url = reverse("edit_instance", args=[self.number])
        self.place_url = reverse("edit_place", args=[self.number])

    def test_create_and_search_same_named_drills_by_details_without_duplicates(self):
        details = {
            "name": "Дрель", "icon": "tool", "description": "Сетевая", "model_name": "Удар-234",
            "manufacturer": "Зенит", "inventory_number": "АБ-00234", "serial_number": "00-X-234",
        }
        self.client.post(reverse("create_place"), {
            "name": "Стеллаж", "description": "У окна",
        })
        response = self.client.post(reverse("create_instance"), details)
        number = Instance.objects.get(model_name=details["model_name"]).number
        self.assertRedirects(response, reverse("catalog_instance", args=[number]))
        drill = Instance.objects.get(number=number)
        for field, value in details.items():
            self.assertEqual(getattr(drill, field), value)
        for query in ("234", "АБ-00234", "зен удар", "00-X", "Сетевая", number):
            result = self.worker.get(reverse("employee_catalog"), {"q": query})
            self.assertEqual(list(result.context["instances"]), [drill])
        result = self.worker.get(reverse("employee_catalog"), {"q": "окна"})
        self.assertEqual([place.number for place in result.context["places"]], [Place.objects.get(description="У окна").number])
        self.assertFalse(CardEdit.objects.exists())

    def test_omitted_optional_details_are_preserved_and_explicit_empty_values_are_logged(self):
        self.drill.inventory_number = "00000001"
        self.drill.save()
        self.client.post(self.item_url, {"name": "Дрель", "version": 0})
        self.assertFalse(CardEdit.objects.exists())
        self.client.post(self.item_url, {"name": "Дрель", "version": 0, "inventory_number": ""})
        self.assertEqual(self.drill.edits.get().changes, [
            {"field": "Инвентарный номер", "before": "00000001", "after": ""},
        ])
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.number, "00000001")
        self.assertEqual(self.drill.inventory_number, "")

    def test_employee_cannot_edit_or_read_admin_history(self):
        for url in (self.item_url, self.place_url):
            self.assertEqual(self.worker.get(url).status_code, 403)
            self.assertEqual(self.worker.post(url, {"name": "Подмена", "version": 0}).status_code, 403)
            self.assertEqual(self.client.post(url, {"name": "Изменено", "version": 0}).status_code, 302)
        for route in ("instance_card", "place_register"):
            response = self.worker.get(reverse(route, args=[self.number]))
            self.assertNotContains(response, "Редактировать")
            self.assertNotContains(response, "История правок")
            self.assertNotContains(response, "admin-a")

    def test_direct_post_cannot_change_identity_ledger_or_desk(self):
        for url in (self.item_url, self.place_url):
            for key in ("number", "position", "position_version", "holder", "place", "is_lost", "inspection_desk"):
                response = self.client.post(url, {"name": "Подмена", "version": 0, key: "12345678"})
                self.assertContains(response, "недоступные")
        for route in ("create_instance", "create_place"):
            response = self.client.post(reverse(route), {
                "name": "Подмена", "number": "12345678", "inspection_desk": "1",
            })
            self.assertContains(response, "недоступные")
        self.assertEqual(Instance.objects.get().name, "Дрель")
        self.assertEqual(Place.objects.get().name, "Стеллаж")
        desk = Place.objects.create(number="00000003", name="Стол", inspection_desk=True)
        url = reverse("edit_place", args=[desk.number])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {"name": "Шкаф", "version": 0}).status_code, 404)
        self.assertFalse(CardEdit.objects.exists())

    def test_stale_form_and_repeat_cannot_overwrite_first_edit(self):
        other = Client()
        other.force_login(self.other)
        for url, card in ((self.item_url, self.drill), (self.place_url, self.place)):
            for client in (self.client, other):
                page = client.get(url)
                self.assertContains(page, self.number)
                self.assertNotContains(page, 'name="number"')
                self.assertEqual(page.context["form"]["version"].value(), 0)
            original = card.name
            data = {"name": "Первый", "version": 0}
            self.assertEqual(self.client.post(url, data).status_code, 302)
            self.assertEqual(self.client.post(url, data).status_code, 409)
            stale = other.post(url, {"version": 0, "name": "Второй"})
            self.assertContains(stale, "Второй", status_code=409)
            self.assertEqual(other.post(url, {**data, "version": 1}).status_code, 302)
            card.refresh_from_db()
            self.assertEqual(card.name, "Первый")
            self.assertEqual(card.description_version, 1)
            edit = card.edits.get()
            self.assertEqual(edit.actor, self.admin)
            self.assertEqual(edit.changes, [{"field": "Название", "before": original, "after": "Первый"}])
            self.assertIsNotNone(edit.edited_at)

    def test_place_shows_departed_items_and_edits_only_to_admin(self):
        self.worker.post(reverse("scanner"), {"code": label_value(ITEM, self.number)})
        self.worker.post(reverse("take_instance", args=[self.number]), {"key": self.worker.session[TAKE_SCAN]["key"]})
        self.client.post(self.place_url, {"version": 0, "name": "Шкаф"})
        register = self.client.get(reverse("catalog_place", args=[self.number]))
        self.assertContains(register, "Выдача · employee", count=1)
        self.assertContains(register, "Дрель · " + self.number)
        self.assertContains(register, "Стеллаж → Шкаф")
        worker = self.worker.get(reverse("place_register", args=[self.number]))
        self.assertNotContains(worker, "Выдача · employee")
        self.assertNotContains(worker, "Стеллаж → Шкаф")
        self.assertIsNone(worker.context["history"])

    def test_edit_opened_before_issue_preserves_holder_history_qr_and_filters(self):
        filters = {"from_catalog": "1", "q": "др", "sort": "name", "view": "grid"}
        url = reverse("edit_instance", args=[self.number], query=filters)
        page = self.client.get(url)
        version = page.context["form"]["version"].value()
        code = label_value(ITEM, self.number)
        self.worker.post(reverse("scanner"), {"code": code})
        self.worker.post(reverse("take_instance", args=[self.number]), {"key": self.worker.session[TAKE_SCAN]["key"]})
        before = list(MovementEvent.objects.values())
        response = self.client.post(url, {"name": "Дрель 2", "version": version, "icon": "tool"})
        self.assertRedirects(response, reverse("catalog_instance", args=[self.number], query=filters))
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.holder, self.employee)
        self.assertEqual(self.drill.position_version, 1)
        self.assertEqual(self.drill.position, Instance.Position.WITH_HOLDER)
        self.assertEqual(list(MovementEvent.objects.values()), before)
        self.assertEqual(len(self.drill.edits.get().changes), 2)
        self.assertRedirects(self.worker.post(reverse("scanner"), {"code": code}),
                             reverse("instance_card", args=[self.number]))
        place_code = label_value(PLACE, self.number)
        self.client.post(self.place_url, {"version": 0, "name": "Шкаф"})
        self.assertEqual(Place.objects.get(number=read_label(place_code).number).name, "Шкаф")

    def test_edit_lost_or_inspected_item_preserves_accounting_state(self):
        desk = Place.objects.create(name="Стол", number="00000003", inspection_desk=True)
        for position in (Instance.Position.WITH_HOLDER, Instance.Position.UNDER_INSPECTION,
                         Instance.Position.CHECK_FAILED):
            lost = position == Instance.Position.WITH_HOLDER
            self.drill.position = position
            self.drill.holder = self.employee if lost else None
            self.drill.place = None if lost else desk
            self.drill.is_lost = lost
            self.drill.save()
            before = Instance.objects.values().get()
            response = self.client.post(self.item_url, {
                "version": self.drill.description_version, "name": self.drill.name, "description": position,
            })
            self.assertEqual(response.status_code, 302)
            self.drill.refresh_from_db()
            before["description"] = position
            before["description_version"] += 1
            self.assertEqual(Instance.objects.values().get(), before)
        self.assertFalse(MovementEvent.objects.exists())

    def test_invalid_form_keeps_details_and_audit_failure_rolls_back_save(self):
        response = self.client.post(self.item_url, {"version": 0, "name": "", "serial_number": "00-ABC"})
        self.assertContains(response, "00-ABC")
        self.assertTrue(response.context["form"].errors["name"])
        with patch.object(CardEdit, "save", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.client.post(self.item_url, {"version": 0, "name": "Новое"})
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.name, "Дрель")
        self.assertEqual(self.drill.description_version, 0)


class ConcurrentCardTests(TransactionTestCase):
    def test_simultaneous_posts_allow_one_edit_and_report_conflict_to_other_admin(self):
        place = Place.objects.create(name="Полка", number="00000001")
        url = reverse("edit_place", args=[place.number])
        ready = Barrier(2, timeout=8)

        def rename(actor):
            try:
                client = Client()
                client.force_login(actor)
                version = client.get(url).context["form"]["version"].value()
                ready.wait()
                return client.post(url, {"name": actor.username, "version": version}).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(rename, [administrator("first"), administrator("second")]))

        self.assertCountEqual(outcomes, [302, 409])
        place.refresh_from_db()
        self.assertEqual(place.description_version, 1)
        self.assertEqual(place.edits.get().actor.username, place.name)
