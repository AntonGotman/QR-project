from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.testing import create_approved_profile
from catalog.models import Instance, Place

from .loss import NOT_HOLDER, report_instance_loss
from .models import MovementEvent, MovementOperation
from .returns import LOST_RETURN, RETURN_SCAN


class LossTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.holder = users.create_user(username="holder")
        cls.other = users.create_user(username="other")
        for employee in (cls.holder, cls.other):
            create_approved_profile(employee)
            grant_employee_permissions(employee)
        cls.drill = Instance.objects.create(
            number="00000001", name="Дрель", holder=cls.holder,
            position=Instance.Position.WITH_HOLDER, position_version=2,
        )
        cls.place = Place.objects.create(number="00000001", name="Стеллаж А")

    def setUp(self):
        self.client.force_login(self.holder)
        self.confirm = reverse("confirm_loss", args=[self.drill.number])
        self.form = {"key": uuid4(), "position_version": self.drill.position_version}

    def test_confirmation_get_is_read_only_and_lost_drill_stays_with_holder_after_retries(self):
        page = self.client.get(reverse("loss_confirmation", args=[self.drill.number]))
        self.assertContains(page, "Подтвердить утерю")
        self.drill.refresh_from_db()
        self.assertFalse(self.drill.is_lost)
        self.assertFalse(MovementEvent.objects.exists())

        for form in (self.form, self.form, {**self.form, "key": uuid4()}):
            self.assertRedirects(self.client.post(self.confirm, form), reverse("my_items"))

        self.drill.refresh_from_db()
        self.assertTrue(self.drill.is_lost)
        self.assertEqual(self.drill.holder, self.holder)
        self.assertIsNone(self.drill.place_id)
        self.assertEqual(self.drill.position, Instance.Position.WITH_HOLDER)
        self.assertEqual(self.drill.position_version, self.form["position_version"])
        self.assertEqual(MovementOperation.objects.count(), 1)
        event = MovementEvent.objects.get()
        self.assertEqual(event.operation.action, MovementOperation.Action.REPORT_LOSS)
        self.assertEqual(event.operation.actor, self.holder)
        self.assertIsNotNone(event.occurred_at)
        personal_list = self.client.get(reverse("my_items"))
        self.assertContains(personal_list, "Утерян")
        self.assertNotContains(personal_list, self.confirm)
        card = self.client.get(reverse("instance_card", args=[self.drill.number]))
        self.assertContains(card, "Сообщение об утере · holder")

    def test_direct_post_from_another_employee_refuses_a_valid_confirmation(self):
        other = Client()
        other.force_login(self.other)

        response = other.post(self.confirm, self.form)

        self.assertContains(response, NOT_HOLDER, status_code=409)
        self.drill.refresh_from_db()
        self.assertFalse(self.drill.is_lost)
        self.assertFalse(MovementOperation.objects.exists())

    def test_direct_post_from_holder_without_approval_is_forbidden(self):
        profile = self.holder.access_profile
        profile.approved_at = None
        profile.approved_by = None
        profile.save(update_fields=["approved_at", "approved_by"])

        self.assertEqual(self.client.post(self.confirm, self.form).status_code, 403)
        self.assertFalse(MovementEvent.objects.exists())

    def test_confirmation_for_previous_holding_is_refused(self):
        Instance.objects.filter(pk=self.drill.pk).update(position_version=3)

        response = self.client.post(self.confirm, self.form)

        self.assertContains(response, "Положение предмета изменилось.", status_code=409)
        self.drill.refresh_from_db()
        self.assertFalse(self.drill.is_lost)
        self.assertFalse(MovementEvent.objects.exists())

    def test_return_already_scanned_before_loss_cannot_clear_holder(self):
        self.assertEqual(self.client.post(reverse("start_return", args=[self.drill.number])).status_code, 302)
        session = self.client.session
        scan = {
            **session[RETURN_SCAN], "item_scanned": True,
            "place_id": self.place.pk, "place_number": self.place.number,
        }
        session[RETURN_SCAN] = scan
        session.save()
        self.client.post(self.confirm, self.form)

        response = self.client.post(
            reverse("confirm_return", args=[self.drill.number, scan["key"]]), {"place": self.place.number},
        )

        self.assertContains(response, LOST_RETURN, status_code=409)
        self.assertContains(
            self.client.post(reverse("start_return", args=[self.drill.number])), LOST_RETURN, status_code=409,
        )
        self.assertEqual(MovementEvent.objects.count(), 1)
        self.drill.refresh_from_db()
        self.assertTrue(self.drill.is_lost)
        self.assertEqual(self.drill.holder, self.holder)

    def test_event_write_failure_rolls_back_loss_mark_and_outcome(self):
        with patch("movements.commands.MovementEvent.objects.create", side_effect=IntegrityError):
            with self.assertRaises(IntegrityError):
                report_instance_loss(actor_id=self.holder.pk, number=self.drill.number, **self.form)

        self.drill.refresh_from_db()
        self.assertFalse(self.drill.is_lost)
        self.assertFalse(MovementOperation.objects.exists())
        self.assertFalse(MovementEvent.objects.exists())

    def test_database_refuses_lost_mark_without_a_holder(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Instance.objects.create(number="00000002", name="Дрель", place=self.place, is_lost=True)
