import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.db import connections, close_old_connections
from django.test import TestCase, TransactionTestCase, Client
from django.urls import reverse
from django.utils import timezone

from .labels import label_url
from .models import Item, Place, PlaceType, Transfer
from .services import Action, Conflict, record_movement
from .tests import command, user
from .transfers import create_group, update_group


class TransferSetup:
    def setUp(self):
        self.a, self.b, self.other = user("Анна"), user("Борис"), user("Другой")
        self.place = Place.objects.create(
            name="Полка", kind=PlaceType.objects.create(name="Стеллаж")
        )
        self.items = [
            Item.objects.create(name=f"Экземпляр {n}", place=self.place)
            for n in range(2)
        ]
        for i in self.items:
            record_movement(self.a.pk, command(i, Action.TAKE))
            i.refresh_from_db()

    def group(self):
        return create_group(
            self.a.pk,
            self.b.pk,
            {
                "key": str(uuid.uuid4()),
                "lines": [(i.pk, i.version) for i in self.items],
            },
        )


class TransferTests(TransferSetup, TestCase):
    def test_browser_steps_full_group_and_repeat(self):
        a, b = Client(), Client()
        a.force_login(self.a)
        b.force_login(self.b)
        start = reverse("transfer_start")
        self.assertContains(a.get(reverse("mine")), "Передать")
        selected = a.post(start, {"items": [i.pk for i in self.items]})
        draft = selected.context["draft"]
        response = a.post(start, {"draft": draft, "code": label_url("us", self.b.pk)})
        sender = a.get(response.url)
        self.assertTrue(sender.context["live"])
        group = sender.context["group"]
        self.assertContains(b.get(reverse("transfers")), str(group.pk))
        page = reverse("transfer", args=[group.pk])
        old_periods = [i.period_id for i in self.items]
        for i in self.items:
            self.assertContains(b.get(page), str(i))
        self.assertContains(
            b.post(page, {"code": label_url("us", self.other.pk)}),
            "Отсканируйте персональную метку",
        )
        for _ in range(2):
            self.assertEqual(
                b.post(page, {"code": label_url("us", self.a.pk)}).status_code, 302
            )
        for i, period in zip(self.items, old_periods):
            i.refresh_from_db()
            self.assertEqual(i.holder, self.b)
            self.assertEqual(i.period_id, period)
            self.assertEqual(i.events.filter(transfer=group).count(), 1)
        self.assertContains(a.get(page), "Завершена")

    def test_cancel_then_new_group_and_wrong_actor(self):
        with self.assertRaises(Conflict):
            create_group(
                self.a.pk,
                self.a.pk,
                {
                    "key": str(uuid.uuid4()),
                    "lines": [(i.pk, i.version) for i in self.items],
                },
            )
        group = self.group()
        with self.assertRaises(Conflict):
            self.group()
        update_group(group.pk, self.a.pk, "cancel", screen=str(group.screen))
        new = self.group()
        old = update_group(group.pk, self.b.pk, "accept", scanned=("us", self.a.pk))
        self.assertEqual(old.state, Transfer.State.CANCELLED)
        new.refresh_from_db()
        self.assertEqual(new.state, Transfer.State.WAITING)
        self.client.force_login(self.other)
        self.assertEqual(
            self.client.get(reverse("transfer", args=[new.pk])).status_code, 403
        )
        self.client.force_login(self.b)
        self.assertEqual(
            self.client.post(
                reverse("transfer_heartbeat", args=[new.pk]),
                {"screen": str(new.screen)},
            ).status_code,
            403,
        )

    def test_expiration_and_return_cancel_whole_group(self):
        group = self.group()
        Transfer.objects.filter(pk=group.pk).update(
            live_until=timezone.now() - timedelta(seconds=1)
        )
        self.assertEqual(
            update_group(
                group.pk, self.a.pk, "heartbeat", screen=str(group.screen)
            ).state,
            Transfer.State.CANCELLED,
        )
        new = self.group()
        record_movement(self.a.pk, command(self.items[1], Action.RETURN, self.place))
        new.refresh_from_db()
        self.assertEqual(new.state, Transfer.State.CANCELLED)
        self.assertEqual(Item.objects.get(pk=self.items[0].pk).holder, self.a)

    def test_delete_requires_settled_custody_and_preserves_transfer(self):
        root = user("root", True)
        root.is_superuser = True
        root.save()
        self.client.force_login(root)
        group = self.group()
        page = reverse("account", args=[self.a.pk])
        payload = {"action": "delete", "confirm_us": self.a.us}
        self.assertEqual(self.client.post(page, payload).status_code, 409)
        self.assertEqual(self.client.post(reverse("account", args=[self.b.pk]), {
            "action": "delete", "confirm_us": self.b.us,
        }).status_code, 409)
        update_group(group.pk, self.b.pk, "accept", scanned=("us", self.a.pk))
        self.assertEqual(self.client.post(page, payload).status_code, 302)
        self.client.force_login(self.b)
        response = self.client.get(reverse("transfer", args=[group.pk]))
        for person in [self.a, self.b]:
            self.assertContains(response, reverse("employee_status", args=[person.us]))
        self.assertNotContains(response, self.a.full_name)
        for item in self.items:
            self.assertContains(response, str(item))

    def test_deactivate_preserves_custody_and_cancels_transfers(self):
        self.client.force_login(user("manager", True))
        for person in (self.a, self.b):
            group = self.group()
            url = reverse("account", args=[person.pk])
            self.assertContains(self.client.get(url), str(group.pk))
            self.assertRedirects(self.client.post(url, {"action": "deactivate"}), url)
            person.refresh_from_db()
            group.refresh_from_db()
            self.assertEqual(person.status, "waiting")
            self.assertEqual(group.state, Transfer.State.CANCELLED)
            self.assertEqual(Item.objects.filter(holder=self.a).count(), 2)
            self.client.post(url, {"action": "activate"})

    def test_block_and_partial_failure(self):
        group = self.group()
        self.client.force_login(user("manager", True))
        self.client.post(
            reverse("account", args=[self.b.pk]),
            {"action": "block", "reason": "Проверка"},
        )
        group.refresh_from_db()
        self.assertEqual(group.state, Transfer.State.CANCELLED)
        self.client.post(reverse("account", args=[self.b.pk]), {"action": "activate"})
        new = self.group()
        Item.objects.filter(pk=self.items[1].pk).update(technical=Item.Technical.CHECK)
        result = update_group(new.pk, self.b.pk, "accept", scanned=("us", self.a.pk))
        self.assertEqual(result.state, Transfer.State.CANCELLED)
        self.assertEqual(Item.objects.filter(holder=self.a).count(), 2)

    def test_k20_return_then_reissue_starts_a_separate_period(self):
        group = self.group()
        tool = self.items[0]
        first = tool.period
        update_group(group.pk, self.b.pk, "accept", scanned=("us", self.a.pk))
        tool.refresh_from_db()
        self.assertEqual(tool.period_id, first.pk)
        record_movement(self.b.pk, command(tool, Action.RETURN, self.place))
        tool.refresh_from_db()
        first.refresh_from_db()
        record_movement(self.a.pk, command(tool, Action.TAKE))
        tool.refresh_from_db()
        self.assertNotEqual(tool.period_id, first.pk)
        self.assertLessEqual(first.ended_at, tool.period.started_at)
        self.assertEqual(tool.periods.count(), 2)


class TransferRaceTest(TransferSetup, TransactionTestCase):
    def test_cancel_and_accept_are_serialized(self):
        group = self.group()
        barrier = Barrier(2)

        def race(cmd):
            close_old_connections()
            try:
                connections["default"].ensure_connection()
                barrier.wait(timeout=8)
                if cmd == "accept":
                    return update_group(
                        group.pk, self.b.pk, cmd, scanned=("us", self.a.pk)
                    ).state
                return update_group(
                    group.pk, self.a.pk, cmd, screen=str(group.screen)
                ).state
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(race, ["cancel", "accept"]))
        self.assertEqual(results[0], results[1])
        owner = self.b if results[0] == Transfer.State.DONE else self.a
        self.assertEqual(Item.objects.filter(holder=owner).count(), 2)
