from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import qrcode
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from catalog.labels import ITEM, PLACE, label_value
from catalog.models import Instance

from .models import MovementEvent, MovementOperation
from .returns import NOT_HOLDER, RETURN_SCAN, SCAN_ITEM, SCAN_PLACE, STALE_RETURN, START_RETURN
from .take import take_instance
from .tests import drill, employee

FOREIGN_ORIGIN = "https://qrtrail-b.example"


@override_settings(QR_ORIGIN="https://qrtrail-a.example")
class ReturnDrillTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.holder = employee("current-holder")
        cls.other = employee("another-employee")
        cls.first = drill("00000001", "Стеллаж А")
        cls.second = drill("00000002", "Стеллаж Б")
        cls.first_place = cls.first.place
        cls.destination = cls.second.place
        cls.take(cls.first, cls.holder)

    @staticmethod
    def take(instance, actor):
        instance.refresh_from_db()
        key = uuid4()
        return take_instance(
            actor_id=actor.pk, number=instance.number, key=key,
            scan={
                "key": str(key), "instance_id": instance.pk,
                "position_version": instance.position_version,
            },
        )

    def setUp(self):
        self.client.force_login(self.holder)
        self.card = reverse("instance_card", args=[self.first.number])
        self.start_url = reverse("start_return", args=[self.first.number])
        self.my_items = reverse("my_items")

    def start(self, client):
        response = client.post(self.start_url)
        self.assertEqual(response.status_code, 302)
        key = client.session[RETURN_SCAN]["key"]
        return response.url, reverse("confirm_return", args=[self.first.number, key])

    def scan_code(self, client, scan_url, kind, number, *, origin=None):
        return client.post(scan_url, {"code": label_value(kind, number, origin=origin)})

    def scan_both(self, client):
        scan_url, confirm = self.start(client)
        self.assertRedirects(self.scan_code(client, scan_url, PLACE, self.destination.number), scan_url)
        self.assertRedirects(self.scan_code(client, scan_url, ITEM, self.first.number), scan_url)
        return confirm

    def assert_held_with_one_issue(self):
        self.first.refresh_from_db()
        self.assertEqual(self.first.holder_id, self.holder.pk)
        self.assertIsNone(self.first.place_id)
        self.assertEqual(MovementEvent.objects.count(), 1)
        self.assertEqual(MovementOperation.objects.count(), 1)

    def test_confirm_after_two_matching_scans_updates_register_holder_and_history(self):
        self.assertContains(self.client.get(self.my_items), f"Дрель · {self.first.number}")
        confirm = self.scan_both(self.client)
        self.assert_held_with_one_issue()

        response = self.client.post(confirm, {"place": self.destination.number})

        self.assertRedirects(response, self.card)
        self.assertNotContains(self.client.get(self.my_items), f"Дрель · {self.first.number}")
        register = reverse("place_register", args=[self.destination.number])
        self.assertContains(self.client.get(register), f"Дрель · {self.first.number}", count=1)
        self.assertContains(self.client.get(register), f"Дрель · {self.second.number}", count=1)
        self.first.refresh_from_db()
        self.assertEqual(self.first.place, self.destination)
        self.assertIsNone(self.first.holder_id)
        self.assertEqual(self.first.position, Instance.Position.AT_PLACE)
        self.second.refresh_from_db()
        self.assertEqual(self.second.place, self.destination)
        events = MovementEvent.objects.filter(operation__instance=self.first).order_by("pk")
        issue, arrival = events
        self.assertEqual(issue.operation.action, MovementOperation.Action.TAKE)
        self.assertEqual(issue.from_place, self.first_place)
        self.assertEqual(arrival.operation.action, MovementOperation.Action.RETURN)
        self.assertEqual(arrival.operation.to_place, self.destination)
        self.assertEqual(arrival.operation.actor, self.holder)
        self.assertContains(self.client.get(self.card), "Возврат · current-holder", count=1)

    def test_missing_scans_and_invalid_labels_keep_holder_place_and_history(self):
        self.client.get(self.card)
        self.assertNotIn(RETURN_SCAN, self.client.session)
        scan_url, confirm = self.start(self.client)
        claimed_place = {"place": self.destination.number}

        self.assertContains(self.client.get(scan_url), SCAN_PLACE)
        self.assertContains(self.client.post(confirm, claimed_place), SCAN_PLACE, status_code=409)
        self.assert_held_with_one_issue()
        for kind, number, origin, message in (
            (ITEM, self.first.number, None, "Это метка предмета."),
            (PLACE, self.destination.number, FOREIGN_ORIGIN, "Метка другой установки."),
            (PLACE, "99999999", None, "Место с таким номером не найдено."),
        ):
            with self.subTest(step="place", kind=kind, number=number, origin=origin):
                reject = self.scan_code(self.client, scan_url, kind, number, origin=origin)
                self.assertContains(reject, message)
                self.assertContains(reject, "Сканировать место возврата")
                self.assertIsNone(self.client.session[RETURN_SCAN]["place_id"])
                self.assert_held_with_one_issue()

        self.assertRedirects(self.scan_code(self.client, scan_url, PLACE, self.destination.number), scan_url)
        self.assertContains(self.client.post(confirm, claimed_place), SCAN_ITEM, status_code=409)
        self.assert_held_with_one_issue()
        for kind, number, origin, message in (
            (PLACE, self.first_place.number, None, "Это метка места."),
            (ITEM, self.second.number, None, "Это другой предмет."),
            (ITEM, self.first.number, FOREIGN_ORIGIN, "Метка другой установки."),
        ):
            with self.subTest(step="item", kind=kind, number=number, origin=origin):
                reject = self.scan_code(self.client, scan_url, kind, number, origin=origin)
                self.assertContains(reject, message)
                self.assertContains(reject, "Сканировать предмет для возврата")
                self.assertFalse(self.client.session[RETURN_SCAN]["item_scanned"])
                self.assertEqual(self.client.session[RETURN_SCAN]["place_id"], self.destination.pk)
                self.assert_held_with_one_issue()

    def test_return_started_before_order_change_requires_a_fresh_scan(self):
        confirm = self.scan_both(self.client)
        session = self.client.session
        session["return_scan"] = session.pop(RETURN_SCAN)
        session.save()

        self.assertContains(
            self.client.post(confirm, {"place": self.destination.number}), START_RETURN, status_code=409,
        )
        self.assert_held_with_one_issue()

    def test_another_employee_cannot_start_or_confirm_holders_return(self):
        confirm = self.scan_both(self.client)
        other = Client()
        other.force_login(self.other)

        self.assertNotContains(other.get(self.my_items), f"Дрель · {self.first.number}")
        self.assertContains(other.post(self.start_url), NOT_HOLDER, status_code=409)
        self.assertContains(
            other.post(confirm, {"place": self.destination.number}), START_RETURN, status_code=409
        )
        self.assert_held_with_one_issue()

    def test_confirmation_checks_destination_before_write_and_reuses_matching_outcome(self):
        confirm = self.scan_both(self.client)
        wrong = self.client.post(confirm, {"place": self.first_place.number})
        self.assertContains(wrong, "Место подтверждения не совпадает", status_code=409)
        self.assert_held_with_one_issue()

        original = {"place": self.destination.number}
        self.assertRedirects(self.client.post(confirm, original), self.card)
        session = self.client.session
        session.pop(RETURN_SCAN)
        session.save()
        self.assertRedirects(self.client.post(confirm, original), self.card)
        conflict = self.client.post(confirm, {"place": self.first_place.number})
        self.assertContains(conflict, "уже использован с другими параметрами.", status_code=409)
        self.assertEqual(MovementEvent.objects.count(), 2)
        self.assertEqual(MovementOperation.objects.count(), 2)

    def test_return_checks_current_holder_and_refuses_previous_holding_after_reissue(self):
        stale_confirmation = self.scan_both(self.client)
        latest = Client()
        latest.force_login(self.holder)
        new_confirmation = self.scan_both(latest)
        place = {"place": self.destination.number}
        self.assertRedirects(latest.post(new_confirmation, place), self.card)
        self.assertContains(
            self.client.post(stale_confirmation, place), NOT_HOLDER, status_code=409
        )

        self.assertEqual(self.take(self.first, self.holder), MovementOperation.Outcome.TAKEN)

        self.assertContains(
            self.client.post(stale_confirmation, place), STALE_RETURN, status_code=409
        )
        self.first.refresh_from_db()
        self.assertEqual(self.first.holder_id, self.holder.pk)
        self.assertIsNone(self.first.place_id)
        self.assertEqual(MovementEvent.objects.count(), 3)
        self.assertEqual(MovementOperation.objects.count(), 3)

    def test_server_photo_uses_same_return_step_checks(self):
        scan_url, _ = self.start(self.client)
        for kind, number in ((PLACE, self.destination.number), (ITEM, self.first.number)):
            content = BytesIO()
            qrcode.make(label_value(kind, number)).save(content, format="PNG")
            photo = SimpleUploadedFile("return.png", content.getvalue(), content_type="image/png")
            self.assertRedirects(self.client.post(scan_url, {"photo": photo}), scan_url)
        self.assertContains(self.client.get(scan_url), "Подтвердить возврат")
        self.assert_held_with_one_issue()

    def test_failed_history_write_rolls_back_return_and_outcome(self):
        confirm = self.scan_both(self.client)
        with patch("movements.commands.MovementEvent.objects.create", side_effect=RuntimeError("write failed")):
            with self.assertRaisesRegex(RuntimeError, "write failed"):
                self.client.post(confirm, {"place": self.destination.number})
        self.assert_held_with_one_issue()
