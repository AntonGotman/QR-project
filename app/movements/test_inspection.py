from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import Client, TestCase
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.models import AccessProfile
from accounts.testing import create_approved_profile
from catalog.labels import ITEM, label_value
from catalog.models import INSPECTION_DESK_NAME, Instance, Place

from .inspection import NOT_UNDER_INSPECTION, STALE_INSPECTION, finish_inspection
from .models import MovementEvent, MovementOperation
from .scan import TAKE_SCAN


class InspectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.administrator = users.create_user(username="administrator")
        profile = create_approved_profile(cls.administrator)
        profile.role = AccessProfile.Role.ADMINISTRATOR
        profile.save(update_fields=["role"])
        cls.employee_user = users.create_user(username="employee")
        create_approved_profile(cls.employee_user)
        grant_employee_permissions(cls.employee_user)
        cls.place = Place.objects.create(name="Стеллаж Б", number="00000002")
        cls.desk = Place.objects.create(name=INSPECTION_DESK_NAME, number="00000003", inspection_desk=True)
        cls.drill = Instance.objects.create(
            name="Дрель", number="00000001", place=cls.desk,
            position=Instance.Position.UNDER_INSPECTION, position_version=2,
        )

    def setUp(self):
        self.client.force_login(self.administrator)
        self.employee = Client()
        self.employee.force_login(self.employee_user)
        self.url = reverse("inspection_result", args=[self.drill.number])
        self.form = {
            "key": uuid4(), "position_version": self.drill.position_version,
            "outcome": MovementOperation.Outcome.PASSED_RELEASED,
        }

    def take_with_valid_scan(self, item):
        scan = self.employee.post(reverse("scanner"), {"code": label_value(ITEM, item.number)})
        self.assertEqual(scan.status_code, 302)
        key = self.employee.session[TAKE_SCAN]["key"]
        return self.employee.post(reverse("take_instance", args=[item.number]), {"key": key})

    def test_pass_with_place_moves_item_to_ordinary_place_and_allows_issue(self):
        form = {**self.form, "outcome": MovementOperation.Outcome.PASSED_PLACED, "place": self.place.pk}
        self.assertEqual(self.client.post(self.url, form).status_code, 302)
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.position, Instance.Position.AT_PLACE)
        self.assertEqual(self.drill.place, self.place)
        event = MovementEvent.objects.get()
        self.assertEqual(event.operation.outcome, MovementOperation.Outcome.PASSED_PLACED)
        self.assertEqual(event.operation.to_place, self.place)
        self.assertEqual(event.from_place, self.desk)
        self.assertEqual(event.operation.actor, self.administrator)

        self.assertEqual(self.take_with_valid_scan(self.drill).status_code, 302)
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.holder, self.employee_user)
        self.assertEqual(MovementEvent.objects.get(operation__action=MovementOperation.Action.TAKE).from_place, self.place)

    def test_released_and_new_cards_are_distinct_unplaced_states_and_both_can_be_issued(self):
        self.assertEqual(self.client.post(self.url, self.form).status_code, 302)
        self.drill.refresh_from_db()
        awaiting = Instance.objects.create(name="Дрель", number="00000002", position=Instance.Position.AWAITING_PLACEMENT)

        self.assertIsNone(self.drill.place_id)
        self.assertIsNone(awaiting.place_id)
        self.assertEqual(self.drill.position, Instance.Position.RELEASED)
        self.assertEqual(MovementEvent.objects.get().operation.outcome, MovementOperation.Outcome.PASSED_RELEASED)
        for item in (awaiting, self.drill):
            self.assertEqual(item.catalog_status, "Не размещено")
            self.assertEqual(self.take_with_valid_scan(item).status_code, 302)
            item.refresh_from_db()
            self.assertEqual(item.holder, self.employee_user)
            event = MovementEvent.objects.get(
                operation__instance=item, operation__action=MovementOperation.Action.TAKE,
            )
            self.assertIsNone(event.from_place_id)
        self.assertEqual(MovementOperation.objects.count(), 3)

    def test_failed_inspection_requires_reason_and_blocks_issue_with_valid_scan(self):
        form = {**self.form, "outcome": MovementOperation.Outcome.CHECK_FAILED}
        self.assertContains(self.client.post(self.url, form), "Укажите причину", status_code=409)
        self.assertFalse(MovementOperation.objects.exists())
        self.assertEqual(self.client.post(self.url, {**form, "reason": "Не включается"}).status_code, 302)
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.position, Instance.Position.CHECK_FAILED)
        self.assertEqual(self.drill.place, self.desk)
        event = MovementEvent.objects.get()
        self.assertEqual(event.operation.reason, "Не включается")
        self.assertEqual(event.operation.outcome, MovementOperation.Outcome.CHECK_FAILED)
        self.assertContains(self.take_with_valid_scan(self.drill), "не прошёл проверку", status_code=409)
        fresh_key = {**form, "key": uuid4(), "position_version": self.drill.position_version, "reason": "Повтор"}
        self.assertContains(self.client.post(self.url, fresh_key), NOT_UNDER_INSPECTION, status_code=409)
        self.assertEqual(MovementOperation.objects.count(), 1)

    def test_replay_returns_saved_result_and_changed_outcome_conflicts(self):
        form = {**self.form, "reason": "Запись проверки"}
        for _ in range(2):
            self.assertRedirects(self.client.post(self.url, form), reverse("catalog_instance", args=[self.drill.number]))
        modified = {**form, "outcome": MovementOperation.Outcome.CHECK_FAILED}
        self.assertContains(self.client.post(self.url, modified), "уже использован", status_code=409)
        self.assertEqual(MovementOperation.objects.count(), 1)
        self.assertEqual(MovementEvent.objects.count(), 1)

    def test_employee_cannot_submit_inspection_result(self):
        self.assertEqual(self.employee.post(self.url, self.form).status_code, 403)
        self.assertFalse(MovementOperation.objects.exists())

    def test_state_version_change_refuses_stale_inspection(self):
        Instance.objects.filter(pk=self.drill.pk).update(position_version=3)
        self.assertContains(self.client.post(self.url, self.form), STALE_INSPECTION, status_code=409)
        self.assertFalse(MovementEvent.objects.exists())

    def test_successful_placement_requires_ordinary_place(self):
        form = {**self.form, "outcome": MovementOperation.Outcome.PASSED_PLACED}
        self.assertContains(self.client.post(self.url, form), "Выберите обычное место", status_code=409)
        self.assertEqual(self.client.post(self.url, {**form, "place": self.desk.pk}).status_code, 400)
        self.assertEqual(self.client.post(self.url, {**self.form, "place": self.place.pk}).status_code, 409)
        self.assertFalse(MovementOperation.objects.exists())

    def test_event_write_failure_rolls_back_position_and_outcome(self):
        with patch("movements.commands.MovementEvent.objects.create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                finish_inspection(
                    actor_id=self.administrator.pk, number=self.drill.number,
                    place_number=None, reason="", **self.form,
                )
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.position, Instance.Position.UNDER_INSPECTION)
        self.assertEqual(self.drill.place, self.desk)
        self.assertFalse(MovementOperation.objects.exists())
