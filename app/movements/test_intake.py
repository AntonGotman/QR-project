from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.models import AccessProfile
from accounts.testing import create_approved_profile
from catalog.labels import ITEM, PLACE, label_value
from catalog.models import INSPECTION_DESK_NAME, Instance, Place

from .intake import SCAN_REQUIRED, STALE_SCAN, intake_instance
from .models import MovementEvent, MovementOperation
from .scan import INTAKE_SCAN, TAKE_SCAN


class IntakeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.administrator = users.create_user(username="administrator")
        profile = create_approved_profile(cls.administrator)
        profile.role = AccessProfile.Role.ADMINISTRATOR
        profile.save(update_fields=["role"])
        cls.holder = users.create_user(username="holder")
        create_approved_profile(cls.holder)
        grant_employee_permissions(cls.holder)
        cls.place = Place.objects.create(number="00000001", name="Стеллаж А")
        cls.desk = Place.objects.create(number="00000003", name=INSPECTION_DESK_NAME, inspection_desk=True)
        cls.drill = Instance.objects.create(
            number="00000001", name="Дрель", holder=cls.holder, is_lost=True,
            position=Instance.Position.WITH_HOLDER, position_version=2,
        )

    def setUp(self):
        self.client.force_login(self.administrator)
        self.employee = Client()
        self.employee.force_login(self.holder)
        self.scan_url = reverse("intake_scan")
        self.form = {"desk_number": self.desk.number, "reason": "Найден после утери"}

    def test_administrator_personal_list_only_shows_own_assignments_and_has_no_employee_actions(self):
        url = reverse("my_items")
        response = self.client.get(url)
        self.assertContains(response, "У вас пока нет предметов")
        self.assertNotContains(response, self.drill.number)
        self.assertContains(response, reverse("scanner"))
        self.assertNotContains(response, reverse("intake_scan"))

        self.drill.holder = self.administrator
        self.drill.is_lost = False
        self.drill.save(update_fields=["holder", "is_lost"])
        response = self.client.get(url)
        self.assertContains(response, reverse("catalog_instance", args=[self.drill.number]))
        self.assertNotContains(response, reverse("start_return", args=[self.drill.number]))
        self.assertEqual(self.client.post(reverse("start_return", args=[self.drill.number])).status_code, 403)

    def test_general_scanner_identifies_without_a_desk_or_operation(self):
        self.desk.delete()
        scanner = reverse("scanner")
        self.assertContains(self.client.get(scanner), "Выбрать файл")
        for kind, route in ((ITEM, "catalog_instance"), (PLACE, "catalog_place")):
            response = self.client.post(scanner, {"code": label_value(kind, self.drill.number)})
            self.assertRedirects(response, reverse(route, args=[self.drill.number]))
            self.assertNotIn(TAKE_SCAN, self.client.session)
            self.assertNotIn(INTAKE_SCAN, self.client.session)
        self.assertEqual(self.client.post(reverse("take_instance", args=[self.drill.number])).status_code, 403)
        self.drill.refresh_from_db()
        self.assertTrue(self.drill.is_lost)
        self.assertEqual(self.drill.holder, self.holder)
        self.assertFalse(MovementOperation.objects.exists())

    def test_catalog_navigation_separates_identification_and_intake(self):
        admin = self.client.get(reverse("catalog"))
        self.assertContains(admin, reverse("scanner"))
        self.assertContains(admin, reverse("inspection_desk"))
        self.assertContains(admin, 'popovertarget="add-menu"')
        self.assertNotContains(admin, self.scan_url)
        self.assertNotContains(admin, reverse("register_inspection_desk"))
        employee = self.employee.get(reverse("employee_catalog"))
        self.assertContains(employee, reverse("scanner"))
        self.assertNotContains(employee, reverse("inspection_desk"))
        self.assertNotContains(employee, 'popovertarget="add-menu"')

    def test_desk_registration_returns_to_the_single_workspace(self):
        self.desk.delete()
        Place.objects.create(number="00000002", name=INSPECTION_DESK_NAME)
        self.assertContains(self.client.get(self.scan_url), "Зарегистрируйте стол", status_code=409)
        url = reverse("inspection_desk")
        self.assertContains(self.client.get(url), "Стол администратора ещё не зарегистрирован")
        for _ in range(2):
            self.assertRedirects(self.client.post(reverse("register_inspection_desk")), url)
        desk = Place.objects.get(inspection_desk=True)
        self.assertRegex(desk.number, r"^[0-9]{10}$")
        response = self.client.get(url)
        for text in (desk.number, "На столе пока нет предметов", "Распечатать метку", self.scan_url):
            self.assertContains(response, text)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Place.objects.create(number="00000004", name=INSPECTION_DESK_NAME, inspection_desk=True)

    def test_scanning_the_desk_label_opens_a_register_without_starting_intake(self):
        label = label_value(PLACE, self.desk.number)
        response = self.client.post(reverse("scanner"), {"code": label}, follow=True)
        self.assertRedirects(response, reverse("catalog_place", args=[self.desk.number]))
        self.assertContains(response, self.desk.number)
        self.assertNotContains(response, self.scan_url)
        self.assertNotIn(INTAKE_SCAN, self.client.session)
        employee = self.employee.post(reverse("scanner"), {"code": label})
        self.assertRedirects(employee, reverse("place_register", args=[self.desk.number]))
        self.assertFalse(MovementEvent.objects.exists())

    def test_employee_cannot_use_desk_actions(self):
        for url in (
            reverse("inspection_desk"), reverse("register_inspection_desk"), self.scan_url,
            self.scan_drill(), reverse("inspection_result", args=[self.drill.number]),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.employee.get(url).status_code, 403)
                self.assertEqual(self.employee.post(url, self.form).status_code, 403)
        self.assertFalse(MovementOperation.objects.exists())

    def test_cancel_or_general_scan_invalidates_pending_intake(self):
        url = self.scan_drill()
        self.assertRedirects(self.client.post(url, {"cancel": "1"}), reverse("inspection_desk"))
        self.assertEqual(self.client.post(url, self.form).status_code, 409)
        url = self.scan_drill()
        response = self.client.post(reverse("scanner"), {"code": label_value(ITEM, self.drill.number)})
        self.assertRedirects(response, reverse("catalog_instance", args=[self.drill.number]))
        self.assertEqual(self.client.post(url, self.form).status_code, 409)
        self.assertFalse(MovementOperation.objects.exists())

    def scan_drill(self):
        response = self.client.post(self.scan_url, {"code": label_value(ITEM, self.drill.number)})
        self.assertEqual(response.status_code, 302)
        return response.url

    def test_intake_of_lost_drill_records_previous_holder_and_replays_success_once(self):
        url = self.scan_drill()
        self.assertContains(self.client.get(url), "Подтвердить приём")
        self.assertFalse(MovementOperation.objects.exists())

        for _ in range(2):
            self.assertRedirects(self.client.post(url, self.form), reverse("catalog_instance", args=[self.drill.number]))
        self.assertEqual(self.client.post(url, {**self.form, "reason": "Другая причина"}).status_code, 409)
        self.assertEqual(self.client.post(url, {**self.form, "desk_number": self.place.number}).status_code, 409)

        self.drill.refresh_from_db()
        self.assertFalse(self.drill.is_lost)
        self.assertIsNone(self.drill.holder_id)
        self.assertEqual(self.drill.place, self.desk)
        self.assertEqual(self.drill.position, Instance.Position.UNDER_INSPECTION)
        self.assertEqual(self.drill.position_version, 3)
        desk = self.client.get(reverse("inspection_desk"))
        for text in (self.drill.number, "Проверяется", self.form["reason"]):
            self.assertContains(desk, text)
        event = MovementEvent.objects.get()
        self.assertEqual(event.previous_holder, self.holder)
        self.assertEqual(event.operation.actor, self.administrator)
        self.assertEqual(event.operation.reason, self.form["reason"])
        self.assertEqual(event.operation.action, MovementOperation.Action.INTAKE)
        self.assertIsNotNone(event.occurred_at)
        self.assertEqual(MovementOperation.objects.count(), 1)

    def test_blocking_holder_leaves_assignment_until_administrator_intake(self):
        get_user_model().objects.filter(pk=self.holder.pk).update(is_active=False)
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.holder, self.holder)
        self.assertTrue(self.drill.is_lost)
        self.assertEqual(self.employee.get(reverse("my_items")).status_code, 302)
        self.assertFalse(MovementEvent.objects.exists())

        self.assertEqual(self.client.post(self.scan_drill(), self.form).status_code, 302)

        self.drill.refresh_from_db()
        self.assertIsNone(self.drill.holder_id)
        self.assertFalse(self.drill.is_lost)
        self.assertEqual(MovementEvent.objects.get().previous_holder_id, self.holder.pk)

    def test_posts_without_matching_scan_or_administrator_role_are_refused(self):
        direct = reverse("intake_confirmation", args=[self.drill.number, uuid4()])
        self.assertContains(self.client.post(direct, self.form), SCAN_REQUIRED, status_code=409)
        scanned = self.scan_drill()
        self.assertEqual(self.employee.post(scanned, self.form).status_code, 403)
        self.assertEqual(self.employee.post(self.scan_url, {"code": label_value(ITEM, self.drill.number)}).status_code, 403)
        self.assertEqual(self.client.post(scanned.replace(self.drill.number, "00000002", 1), self.form).status_code, 409)
        self.assertEqual(self.client.post(scanned, {**self.form, "desk_number": self.place.number}).status_code, 409)
        self.assertEqual(self.client.post(scanned, {**self.form, "reason": "   "}).status_code, 400)
        self.assertFalse(MovementOperation.objects.exists())

    def test_place_and_foreign_labels_clear_the_current_scan(self):
        for code, hint in (
            (label_value(PLACE, self.desk.number), "Это метка места."),
            (label_value(ITEM, self.drill.number, origin="https://other.example"), "Метка другой установки."),
        ):
            url = self.scan_drill()
            self.assertContains(self.client.post(self.scan_url, {"code": code}), hint)
            self.assertContains(self.client.post(url, self.form), SCAN_REQUIRED, status_code=409)
        self.assertFalse(MovementEvent.objects.exists())

    def test_confirmation_refuses_stale_scan(self):
        url = self.scan_drill()
        Instance.objects.filter(pk=self.drill.pk).update(position_version=3)

        self.assertContains(self.client.post(url, self.form), STALE_SCAN, status_code=409)

        self.assertFalse(MovementOperation.objects.exists())

    def test_take_with_valid_scan_refuses_item_under_inspection(self):
        self.assertEqual(self.client.post(self.scan_drill(), self.form).status_code, 302)
        response = self.employee.post(reverse("scanner"), {"code": label_value(ITEM, self.drill.number)})
        self.assertNotContains(self.employee.get(response.url), ">Взять<")
        key = self.employee.session[TAKE_SCAN]["key"]

        refused = self.employee.post(reverse("take_instance", args=[self.drill.number]), {"key": key})

        self.assertContains(refused, "Предмет проверяется. Выдача недоступна.", status_code=409)
        self.assertEqual(MovementOperation.objects.count(), 1)
        self.assertEqual(MovementEvent.objects.count(), 1)

    def test_event_write_failure_rolls_back_intake_and_preserves_loss(self):
        self.scan_drill()
        session = self.client.session
        with patch("movements.commands.MovementEvent.objects.create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                intake_instance(
                    actor_id=self.administrator.pk, number=self.drill.number,
                    key=session[INTAKE_SCAN]["key"], session=session, **self.form,
                )

        self.drill.refresh_from_db()
        self.assertEqual(self.drill.holder, self.holder)
        self.assertTrue(self.drill.is_lost)
        self.assertIsNone(self.drill.place_id)
        self.assertFalse(MovementOperation.objects.exists())

    def test_ordinary_return_and_first_placement_cannot_use_the_desk(self):
        self.drill.is_lost = False
        self.drill.save(update_fields=["is_lost"])
        url = self.employee.post(reverse("start_return", args=[self.drill.number])).url
        self.assertContains(
            self.employee.post(url, {"code": label_value(PLACE, self.desk.number)}),
            "Стол администратора предназначен для приёма",
        )
        awaiting = Instance.objects.create(
            name="Дрель", number="00000002", position=Instance.Position.AWAITING_PLACEMENT,
        )
        placement = reverse("initial_placement", args=[awaiting.number])
        self.assertEqual(self.client.post(placement, {"place": self.desk.pk, "key": uuid4()}).status_code, 200)
        awaiting.refresh_from_db()
        self.assertIsNone(awaiting.place_id)
        self.assertFalse(MovementOperation.objects.exists())
