from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.core.exceptions import PermissionDenied
from django.db import close_old_connections, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from accounts.access import TAKE_INSTANCE, VIEW_INSTANCE, can_take_instance
from accounts.testing import create_approved_profile
from catalog.labels import ITEM, PLACE, label_value
from catalog.management.commands.seed_demo import DEMO_PASSWORD, DEMO_USERNAME
from catalog.models import Instance, Place

from .models import MovementEvent, MovementOperation
from .take import take_instance


def employee(username, *, may_take=True, has_profile=True):
    user = get_user_model().objects.create_user(username=username)
    if has_profile:
        create_approved_profile(user)
    permissions = (VIEW_INSTANCE, TAKE_INSTANCE) if may_take else (VIEW_INSTANCE,)
    for permission in permissions:
        app_label, codename = permission.split(".")
        user.user_permissions.add(
            Permission.objects.get(content_type__app_label=app_label, codename=codename)
        )
    return user


def drill(number, place_name):
    place = Place.objects.create(number=number, name=place_name)
    return Instance.objects.create(number=number, name="Дрель", place=place)


class TakeDrillTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first_employee = employee("first-employee")
        cls.second_employee = employee("second-employee")
        cls.reader = employee("read-only", may_take=False)
        cls.first_drill = drill("00000001", "Стеллаж А")
        cls.second_drill = drill("00000002", "Стеллаж Б")

    def setUp(self):
        self.client.force_login(self.first_employee)
        self.scanner = reverse("scanner")
        self.card = reverse("instance_card", args=[self.first_drill.number])
        self.take = reverse("take_instance", args=[self.first_drill.number])
        self.my_items = reverse("my_items")

    def scan(self, client, instance):
        response = client.post(self.scanner, {"code": label_value(ITEM, instance.number)}, follow=True)
        self.assertContains(response, instance.number)
        return response.context["take_key"]

    def test_take_after_scan_updates_card_lists_and_history_once(self):
        first_place = self.first_drill.place
        register = reverse("place_register", args=[first_place.number])
        list_entry = f"Дрель · {self.first_drill.number}"
        self.assertContains(self.client.get(register), list_entry)
        self.assertNotContains(self.client.get(self.my_items), list_entry)

        key = self.scan(self.client, self.first_drill)
        self.assertIsNotNone(key)
        self.assertFalse(MovementOperation.objects.exists())
        taken = self.client.post(self.take, {"key": key, "holder": self.second_employee.pk})

        self.assertRedirects(taken, self.card)
        self.assertContains(self.client.get(self.card), "Предмет у вас.")
        self.assertNotContains(self.client.get(register), list_entry)
        self.assertContains(self.client.get(self.my_items), list_entry)
        other = Client()
        other.force_login(self.second_employee)
        self.assertNotContains(other.get(self.my_items), list_entry)
        self.first_drill.refresh_from_db()
        self.assertEqual(self.first_drill.holder, self.first_employee)
        self.assertEqual(self.first_drill.position, Instance.Position.WITH_HOLDER)
        self.assertIsNone(self.first_drill.place_id)
        self.second_drill.refresh_from_db()
        self.assertEqual(self.second_drill.position, Instance.Position.AT_PLACE)
        self.assertEqual(self.second_drill.place.number, "00000002")
        event = MovementEvent.objects.get(operation__instance=self.first_drill)
        self.assertEqual(event.operation.actor, self.first_employee)
        self.assertEqual(event.operation.action, MovementOperation.Action.TAKE)
        self.assertEqual(event.from_place, first_place)
        self.assertEqual(MovementOperation.objects.get().outcome, MovementOperation.Outcome.TAKEN)

    def test_confirm_with_same_parameters_returns_saved_success_after_scan_is_cleared(self):
        key = self.scan(self.client, self.first_drill)
        self.assertRedirects(self.client.post(self.take, {"key": key}), self.card)
        self.client.get(self.scanner)

        self.assertRedirects(self.client.post(self.take, {"key": key}), self.card)
        self.assertEqual(MovementOperation.objects.count(), 1)
        self.assertEqual(MovementEvent.objects.count(), 1)

    def test_confirm_already_held_returns_same_refusal_without_second_event(self):
        other = Client()
        other.force_login(self.second_employee)
        competing_key = self.scan(other, self.first_drill)
        own_key = self.scan(self.client, self.first_drill)
        self.assertRedirects(self.client.post(self.take, {"key": own_key}), self.card)

        self.assertContains(
            other.post(self.take, {"key": competing_key}), "Этот предмет уже выдан.", status_code=409
        )
        other.get(self.scanner)
        self.assertContains(
            other.post(self.take, {"key": competing_key}), "Этот предмет уже выдан.", status_code=409
        )
        self.assertNotContains(other.get(self.card), ">Взять<")
        self.assertEqual(
            MovementOperation.objects.get(actor=self.second_employee).outcome,
            MovementOperation.Outcome.ALREADY_HELD,
        )
        self.assertEqual(MovementEvent.objects.count(), 1)
        self.first_drill.refresh_from_db()
        self.assertEqual(self.first_drill.holder, self.first_employee)

    def test_confirm_without_matching_scan_or_with_replaced_scan_cannot_take(self):
        self.assertNotContains(self.client.get(self.card), ">Взять<")
        self.assertEqual(self.client.post(self.take, {"key": uuid4()}).status_code, 409)
        key = self.scan(self.client, self.first_drill)
        other_take = reverse("take_instance", args=[self.second_drill.number])
        self.assertEqual(self.client.post(other_take, {"key": key}).status_code, 409)
        other = Client()
        other.force_login(self.first_employee)
        self.assertEqual(other.post(self.take, {"key": key}).status_code, 409)
        self.scan(self.client, self.second_drill)
        self.assertEqual(self.client.post(self.take, {"key": key}).status_code, 409)
        new_key = self.scan(self.client, self.first_drill)
        self.client.post(self.scanner, {"code": label_value(PLACE, self.first_drill.number)})
        self.assertEqual(self.client.post(self.take, {"key": new_key}).status_code, 409)
        self.assertFalse(MovementOperation.objects.exists())

    def test_reused_key_for_different_instance_returns_conflict(self):
        key = self.scan(self.client, self.first_drill)
        self.assertRedirects(self.client.post(self.take, {"key": key}), self.card)
        self.scan(self.client, self.second_drill)

        other_take = reverse("take_instance", args=[self.second_drill.number])
        response = self.client.post(other_take, {"key": key})

        self.assertContains(response, "уже использован с другими параметрами.", status_code=409)
        self.assertEqual(MovementOperation.objects.count(), 1)
        self.assertEqual(MovementEvent.objects.count(), 1)

    def test_confirm_requires_write_permission_after_scan_and_csrf(self):
        key = self.scan(self.client, self.first_drill)
        permission = Permission.objects.get(content_type__app_label="catalog", codename="take_instance")
        self.first_employee.user_permissions.remove(permission)
        self.assertEqual(self.client.post(self.take, {"key": key}).status_code, 403)
        with self.assertRaises(PermissionDenied):
            take_instance(
                actor_id=self.first_employee.pk, number=self.first_drill.number, key=key,
                scan={"key": key, "instance_id": self.first_drill.pk},
            )
        self.client.force_login(self.reader)
        self.assertIsNone(self.scan(self.client, self.first_drill))
        self.assertEqual(self.client.post(self.take, {"key": key}).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.second_employee)
        self.assertEqual(csrf_client.post(self.take, {"key": key}).status_code, 403)
        self.assertFalse(MovementOperation.objects.exists())

    def test_event_write_failure_rolls_back_position_and_operation(self):
        key = self.scan(self.client, self.first_drill)
        with patch("movements.commands.MovementEvent.objects.create", side_effect=RuntimeError("write failed")):
            with self.assertRaisesRegex(RuntimeError, "write failed"):
                self.client.post(self.take, {"key": key})

        self.first_drill.refresh_from_db()
        self.assertEqual(self.first_drill.position, Instance.Position.AT_PLACE)
        self.assertIsNotNone(self.first_drill.place_id)
        self.assertIsNone(self.first_drill.holder_id)
        self.assertFalse(MovementOperation.objects.exists())
        self.assertFalse(MovementEvent.objects.exists())


class ConcurrentTakeTests(TransactionTestCase):
    def compete(self, instance, commands):
        start = Barrier(2, timeout=5)

        def confirm(command):
            actor_id, key = command
            close_old_connections()
            try:
                start.wait()
                return take_instance(
                    actor_id=actor_id, number=instance.number, key=key,
                    scan={"key": str(key), "instance_id": instance.pk},
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            return list(pool.map(confirm, commands))

    def test_two_employees_taking_same_instance_create_one_issue(self):
        first, second = employee("first"), employee("second")
        instance = drill("00000001", "Стеллаж А")

        outcomes = self.compete(instance, [(first.pk, uuid4()), (second.pk, uuid4())])

        self.assertCountEqual(
            outcomes, [MovementOperation.Outcome.TAKEN, MovementOperation.Outcome.ALREADY_HELD]
        )
        instance.refresh_from_db()
        event = MovementEvent.objects.get()
        self.assertEqual(event.operation.actor_id, instance.holder_id)
        self.assertEqual(MovementOperation.objects.count(), 2)

    def test_concurrent_retry_with_same_key_reuses_one_issue(self):
        actor = employee("employee")
        instance = drill("00000001", "Стеллаж А")
        command = actor.pk, uuid4()

        outcomes = self.compete(instance, [command, command])

        self.assertEqual(outcomes, [MovementOperation.Outcome.TAKEN] * 2)
        self.assertEqual(MovementOperation.objects.count(), 1)
        self.assertEqual(MovementEvent.objects.count(), 1)


@override_settings(DEMO_MODE=True)
class DemoSeedTests(TestCase):
    def test_fresh_demo_has_four_distinct_numbers_and_reuses_them_on_repeat(self):
        call_command("seed_demo", stdout=StringIO())
        places = set(Place.objects.values_list("number", flat=True))
        items = set(Instance.objects.values_list("number", flat=True))
        self.assertEqual(len(places | items), 4)
        for number in places | items:
            self.assertRegex(number, r"^[0-9]{10}$")
        call_command("seed_demo", stdout=StringIO())
        self.assertSetEqual(places, set(Place.objects.values_list("number", flat=True)))
        self.assertSetEqual(items, set(Instance.objects.values_list("number", flat=True)))

    @patch.dict("os.environ", {"QR_PHONE_PASSWORD": "phone-demo-password"})
    def test_seed_upgrades_old_demo_employee_and_preserves_issued_drill(self):
        actor = employee(DEMO_USERNAME, may_take=False, has_profile=False)
        actor.set_password(DEMO_PASSWORD)
        actor.save(update_fields=["password"])

        call_command("seed_demo", legacy=True, stdout=StringIO())
        instance = Instance.objects.get(number="00000001")
        key = uuid4()
        self.assertEqual(
            take_instance(
                actor_id=actor.pk, number=instance.number, key=key,
                scan={"key": str(key), "instance_id": instance.pk},
            ),
            MovementOperation.Outcome.TAKEN,
        )
        call_command("seed_demo", stdout=StringIO())

        upgraded_actor = get_user_model().objects.get(pk=actor.pk)
        self.assertTrue(upgraded_actor.check_password("phone-demo-password"))
        self.assertTrue(can_take_instance(upgraded_actor))
        instance.refresh_from_db()
        self.assertEqual(instance.holder_id, actor.pk)
        self.assertIsNone(instance.place_id)
        self.assertEqual(MovementEvent.objects.count(), 1)
