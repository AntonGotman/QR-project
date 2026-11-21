import uuid
from django.core.exceptions import PermissionDenied
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import AuditEvent
from .issues import apply_issue, send_notice
from .labels import label_url
from .models import Incident, Item, Place, PlaceType, Transfer
from .services import Action, Conflict, record_movement
from .tests import command, user
from .transfers import create_group


class IssueTests(TestCase):
    def setUp(self):
        self.a, self.b, self.manager = user("Анна"), user("Борис"), user("Мастер", True)
        self.place = Place.objects.create(
            name="Полка", kind=PlaceType.objects.create(name="Стеллаж")
        )
        self.zone = Place.objects.create(
            name="Приём", kind=self.place.kind, is_zone=True
        )
        self.item = Item.objects.create(name="Дрель", place=self.place)
        self.client.force_login(self.a)
        self.admin = Client()
        self.admin.force_login(self.manager)

    def data(self, action, **kwargs):
        self.item.refresh_from_db()
        return {
            "item": self.item.pk,
            "version": self.item.version,
            "health": self.item.technical,
            "action": action,
            "key": str(uuid.uuid4()),
            **kwargs,
        }

    def report(self, actor, action, **kwargs):
        return apply_issue(actor.pk, self.data(action, **kwargs))

    def found(self, actor):
        return self.report(
            actor, "found", observation="outside", finding="unattended"
        ).report

    def test_k13_interrupted_finding_and_special_return(self):
        record_movement(self.a.pk, command(self.item, Action.TAKE))
        find = self.found(self.b)
        self.item.refresh_from_db()
        self.assertEqual(self.item.holder, self.a)
        self.assertTrue(self.manager.notices.filter(event=find.event).exists())
        self.assertFalse(self.a.notices.exists())
        client = Client()
        client.force_login(self.b)
        self.assertContains(
            client.get(reverse("item", args=[self.item.pk])),
            f"Продолжить оформление находки № {find.pk}",
        )
        self.admin.post(reverse("read_issue", args=[find.pk]))
        find.refresh_from_db()
        self.assertIsNotNone(find.read_at)
        self.assertIsNone(find.resolution)
        event = self.report(self.b, "place_found", issue=find.pk, place=self.place.pk)
        self.item.refresh_from_db()
        self.assertIsNone(self.item.holder)
        self.assertEqual(self.item.place, self.place)
        self.assertTrue(self.a.notices.filter(event=event).exists())
        find.refresh_from_db()
        self.assertEqual(find.resolution, event)

    def test_k14_ordinary_zone_handoff_allows_immediate_checkout(self):
        find = self.found(self.b)
        self.item.unrestricted = False
        self.item.save()
        self.report(self.b, "zone_found", issue=find.pk, place=self.zone.pk)
        self.item.refresh_from_db()
        self.assertEqual(self.item.technical, Item.Technical.READY)
        record_movement(self.a.pk, command(self.item, Action.TAKE))
        self.assertEqual(self.item.periods.get().source, self.zone)

    def test_k15_cancel_wrong_place_and_completed_fault(self):
        scanned = self.client.post(
            reverse("scanner"), {"code": label_url("item", self.item.pk)}
        )
        token = self.client.get(scanned.url).context["ticket"]
        start = self.client.get(
            reverse("problem_action", args=[self.item.pk, "fault"]), {"scan": token}
        )
        scan = self.client.post(start.url, {"note": "Вибрация"})
        wrong = self.client.post(scan.url, {"code": label_url("place", self.place.pk)})
        self.assertContains(wrong, "отсканируйте зону")
        confirm = self.client.post(scan.url, {"code": label_url("place", self.zone.pk)})
        self.item.refresh_from_db()
        self.assertEqual(self.item.place, self.place)
        self.assertEqual(self.item.technical, Item.Technical.READY)
        done = self.client.post(confirm.url)
        self.assertEqual(done.status_code, 302)
        self.assertEqual(done.url, self.client.post(confirm.url).url)
        self.item.refresh_from_db()
        self.assertEqual(self.item.technical, Item.Technical.CHECK)
        self.assertEqual(self.item.place, self.zone)
        with self.assertRaises(Conflict):
            record_movement(self.a.pk, command(self.item, Action.TAKE))

    def test_k16_technical_decisions_keep_own_history(self):
        inspection = self.report(self.a, "fault", place=self.zone.pk).report
        with self.assertRaises(PermissionDenied):
            self.report(self.a, "ready", note="Осмотр")
        self.report(self.manager, "broken", note="Повреждена оснастка")
        self.item.refresh_from_db()
        with self.assertRaises(Conflict):
            record_movement(self.a.pk, command(self.item, Action.TAKE))
        self.report(self.manager, "ready", note="Ремонт завершён")
        self.item.refresh_from_db()
        record_movement(self.a.pk, command(self.item, Action.TAKE))
        inspection.refresh_from_db()
        self.assertEqual(inspection.resolution.after["technical"], "broken")
        url = reverse("item", args=[self.item.pk])
        technical = self.admin.get(url, {"history": "technical"})
        self.assertContains(technical, "Ремонт завершён")
        self.assertNotContains(
            self.admin.get(url, {"history": "incidents"}), "Ремонт завершён"
        )

    def test_k17_explicit_missing_and_finding_on_checkout(self):
        missing = self.report(self.a, "missing", place=self.place.pk)
        self.assertEqual(missing, self.report(self.b, "missing", place=self.place.pk))
        find = self.found(self.a)
        self.item.refresh_from_db()
        self.assertTrue(self.item.missing)
        self.assertContains(
            self.client.get(reverse("place", args=[self.place.pk])), "Не найден"
        )
        with self.assertRaises(Conflict):
            record_movement(self.a.pk, command(self.item, Action.TAKE))
        acquired = self.report(self.a, "take_found", issue=find.pk)
        self.item.refresh_from_db()
        self.assertFalse(self.item.missing)
        self.assertEqual(self.item.holder, self.a)
        self.assertEqual(Incident.objects.get(event=missing).resolution, acquired)

    def test_repeated_missing_report_shows_existing_mark_to_another_employee(self):
        self.item.missing = True
        self.item.save(update_fields=["missing"])
        first = self.report(self.a, "missing", place=self.place.pk)
        self.client.force_login(self.b)
        form = self.client.get(
            reverse("problem_action", args=[self.item.pk, "missing"])
        )
        confirm = self.client.post(form.url)
        response = self.client.post(confirm.url, follow=True)
        self.assertContains(response, "Отсутствие этого предмета уже отмечено.")
        self.assertEqual(Incident.objects.filter(kind=Incident.Kind.MISSING).count(), 1)
        self.assertEqual(
            self.client.get(reverse("incident", args=[first.report.pk])).status_code,
            403,
        )

    def test_k18_archived_scan_restore_same_id_and_old_holder_recorded(self):
        record_movement(self.a.pk, command(self.item, Action.TAKE))
        retired = self.report(
            self.manager,
            "retire",
            basis="loss",
            note="Поиск и сверка у держателя завершены",
        )
        self.assertEqual(retired.before["holder"], self.a.pk)
        self.assertIsNotNone(self.item.periods.get().ended_at)
        self.assertNotContains(self.client.get(reverse("workspace")), str(self.item))
        self.assertEqual(
            self.client.get(reverse("item", args=[self.item.pk])).status_code, 404
        )
        scan = self.client.post(
            reverse("scanner"), {"code": label_url("item", self.item.pk)}
        )
        self.assertContains(self.client.get(scan.url), "Сообщить о находке")
        found = self.report(
            self.a, "archived", observation="place", place=self.place.pk
        )
        with self.assertRaises(PermissionDenied):
            self.report(
                self.a, "restore", place=self.zone.pk, condition="ready", note="Найден"
            )
        restored = self.report(
            self.manager,
            "restore",
            place=self.zone.pk,
            condition="check",
            note="Принято",
        )
        self.item.refresh_from_db()
        self.assertFalse(self.item.archived)
        self.assertIsNone(self.item.holder)
        self.assertEqual(self.item.technical, "check")
        self.assertEqual(self.item.place, self.zone)
        self.assertEqual(Incident.objects.get(event=found).resolution, restored)

    def test_k19_empty_notice_confirmation_and_cancel(self):
        target = reverse("send_notice", args=[self.a.pk])
        token = self.admin.get(target).context["ticket"]
        empty = self.admin.post(
            target, {"ticket": token, "kind": "warning", "text": ""}
        )
        self.assertContains(empty, "Текст не заполнен")
        self.admin.get(target)
        self.assertFalse(self.a.notices.exists())
        for _ in range(2):
            self.admin.post(target, {"ticket": empty.context["ticket"]})
        n = self.a.notices.get()
        self.assertEqual(n.kind, "warning")
        self.assertTrue(self.a.can_work)
        self.client.post(reverse("acknowledge", args=[n.pk]))
        n.refresh_from_db()
        self.assertIsNotNone(n.acknowledged_at)

    def test_k12_k19_limited_mode_cancels_group_allows_returns_only(self):
        record_movement(self.a.pk, command(self.item, Action.TAKE))
        self.item.refresh_from_db()
        group = create_group(
            self.a.pk,
            self.b.pk,
            {"key": str(uuid.uuid4()), "lines": [[self.item.pk, self.item.version]]},
        )
        a, b = [
            send_notice(
                self.manager.pk,
                self.a.pk,
                "finish",
                "Вернуть оборудование",
                uuid.uuid4(),
            )
            for _ in range(2)
        ]
        group.refresh_from_db()
        self.assertEqual(group.state, Transfer.State.CANCELLED)
        profile = self.client.get(reverse("profile"))
        for demand in [a, b]:
            self.assertContains(profile, f"№ {demand.pk} ·")
        self.client.post(reverse("acknowledge", args=[a.pk]))
        self.assertEqual(self.client.get(reverse("workspace")).status_code, 403)
        self.assertEqual(self.client.get(reverse("transfer_start")).status_code, 403)
        self.assertContains(self.client.get(reverse("scanner")), "<video")
        record_movement(self.a.pk, command(self.item, Action.RETURN, self.place))
        self.item.refresh_from_db()
        with self.assertRaises(PermissionDenied):
            record_movement(self.a.pk, command(self.item, Action.TAKE))
        self.admin.post(reverse("release_notice", args=[a.pk]))
        self.assertEqual(self.client.get(reverse("workspace")).status_code, 403)
        self.admin.post(reverse("release_notice", args=[b.pk]))
        self.assertEqual(self.client.get(reverse("workspace")).status_code, 200)

    def test_protected_admin_and_notice_visibility(self):
        self.manager.is_superuser = True
        self.manager.save()
        self.assertIsNone(
            send_notice(self.manager.pk, self.manager.pk, "finish", "", uuid.uuid4())
        )
        self.assertTrue(AuditEvent.objects.filter(action="protected_denied").exists())
        n = send_notice(
            self.manager.pk, self.b.pk, "info", "Только адресату", uuid.uuid4()
        )
        self.assertNotContains(self.client.get(reverse("notices")), "Только адресату")
        self.assertEqual(
            self.client.post(reverse("acknowledge", args=[n.pk])).status_code, 404
        )
