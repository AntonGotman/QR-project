from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.db import close_old_connections, connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from .issues import apply_issue
from .labels import label_url
from .models import Incident, Item, Place, PlaceType, Stocktake
from .services import Action, Conflict, record_movement
from .stocktakes import (
    DEPARTED,
    MISSING,
    PRESENT,
    REVIEW,
    UNCHECKED,
    close_stocktake,
    correct_observation,
    observe,
    open_stocktake,
    preview,
)
from .tests import command, user


class StocktakeTests(TestCase):
    def setUp(self):
        self.admin = user("Мастер", True)
        self.worker = user("Ирина")
        self.client.force_login(self.admin)
        kind = PlaceType.objects.create(name="Стол")
        self.p, self.q, self.z = [
            Place.objects.create(name=name, kind=kind, is_zone=name == "Зона")
            for name in ("Стол А", "Стол Б", "Зона")
        ]
        self.i = Item.objects.create(name="Дрель", place=self.p)
        self.j = Item.objects.create(name="Дрель", place=self.p)

    def start(self):
        return open_stocktake(self.admin.pk, "Обход", "", [self.p.pk, self.z.pk])

    def mark(self, audit, item, method="qr", key=None):
        return observe(
            self.admin.pk, audit.pk, item.pk, self.p.pk, method, key or uuid4()
        )

    def test_workflow_progress_uses_current_placements(self):
        audit = self.start()
        page = reverse("stocktake", args=[audit.pk])
        result = self.client.get(page, {"place": self.p.pk})
        self.assertEqual(result.context["progress"]["expected"], 2)
        self.assertEqual(result.context["progress"]["settled"], 0)
        self.mark(audit, self.i)
        result = self.client.get(page, {"place": self.p.pk})
        self.assertEqual(result.context["progress"]["settled"], 1)
        self.assertEqual(result.context["progress"]["remaining"], 1)
        self.assertContains(result, 'class="audit-progress"')
        self.assertContains(result, self.p.name)

    def test_k21_fixed_scope_and_access(self):
        record_movement(self.worker.pk, command(self.i, Action.TAKE))
        audit = self.start()
        self.assertEqual([x["item"] for x in audit.baseline], [self.j.pk])
        with self.assertRaises(Conflict):
            open_stocktake(self.admin.pk, "Пересечение", "", [self.z.pk])
        open_stocktake(self.admin.pk, "Независимый обход", "", [self.q.pk])
        with self.assertRaises(PermissionDenied):
            open_stocktake(self.worker.pk, "Обход", "")
        self.mark(audit, self.j)
        page = reverse("stocktake", args=[audit.pk])
        self.assertContains(self.client.get(page), str(self.j))
        self.client.force_login(self.worker)
        for url in (
            page,
            reverse("stocktake_summary", args=[audit.pk]),
            reverse("stocktake_pdf", args=[audit.pk]),
        ):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_k22_browser_manual_scan_duplicates_and_mismatch(self):
        audit = self.start()
        page = reverse("stocktake", args=[audit.pk])
        ticket = self.client.get(page).context["ticket"]
        chosen = self.client.post(
            page,
            {
                "operation": "scan",
                "ticket": ticket,
                "code": label_url("place", self.p.pk),
            },
        )
        at = chosen.url
        ticket = self.client.get(at).context["ticket"]
        post = {
            "operation": "scan",
            "ticket": ticket,
            "code": label_url("item", self.i.pk),
        }
        self.client.post(at, post)
        self.client.post(at, post)
        self.mark(audit, self.i)
        ticket = self.client.get(at).context["ticket"]
        lookup = self.client.post(
            at, {"operation": "lookup", "ticket": ticket, "number": f"П-{self.j.pk}"}
        )
        self.assertContains(lookup, "Подтвердить физическое наличие")
        lookup = self.client.post(
            at, {"operation": "lookup", "ticket": ticket, "number": self.j.printed_number}
        )
        self.assertContains(lookup, str(self.j))
        manual = lookup.context["manual"]["ticket"]
        self.client.post(at, {"operation": "confirm", "ticket": manual})
        other = Item.objects.create(name="Ключ", place=self.q)
        held = Item.objects.create(name="Комплект", place=self.q)
        record_movement(self.worker.pk, command(held, Action.TAKE))
        mismatch = self.mark(audit, other)
        self.mark(audit, held)
        held.refresh_from_db()
        self.assertEqual(held.holder, self.worker)
        correction = correct_observation(self.admin.pk, audit.pk, mismatch.pk)
        self.assertEqual(
            correction, correct_observation(self.admin.pk, audit.pk, mismatch.pk)
        )
        report = preview(self.admin.pk, audit.pk)[1]
        self.assertEqual(report["counts"], {PRESENT: 2, UNCHECKED: 1})
        self.assertEqual(len(report["observations"]), 5)
        self.assertIn("вручную", report["observations"][2]["method"])
        self.assertIn(str(correction.pk), report["observations"][3]["correction"])

    def test_k23_movement_back_to_same_place_and_stale_preview(self):
        audit = self.start()
        self.mark(audit, self.i, "missing")
        self.mark(audit, self.j, "missing")
        old = preview(self.admin.pk, audit.pk)[2]
        record_movement(self.worker.pk, command(self.i, Action.TAKE))
        self.i.refresh_from_db()
        record_movement(self.worker.pk, command(self.i, Action.RETURN, self.p))
        with self.assertRaises(Conflict):
            close_stocktake(self.admin.pk, audit.pk, old, True)
        _, report, digest = preview(self.admin.pk, audit.pk)
        self.assertCountEqual(
            [r["status"] for r in report["rows"]], [MISSING, DEPARTED, UNCHECKED]
        )
        self.assertEqual(len(report["movements"]), 2)
        with self.assertRaises(Conflict):
            close_stocktake(self.admin.pk, audit.pk, digest, False)
        closed = close_stocktake(self.admin.pk, audit.pk, digest, True)
        self.assertEqual(
            closed.closed, close_stocktake(self.admin.pk, audit.pk, old, True).closed
        )
        self.i.refresh_from_db()
        self.j.refresh_from_db()
        self.assertFalse(self.i.missing)
        self.assertTrue(self.j.missing)
        self.assertEqual(Incident.objects.filter(kind="missing").count(), 1)

    def test_conflicting_observations_require_recheck_and_confirmation_clears_old_flag(
        self,
    ):
        audit = self.start()
        event = apply_issue(
            self.admin.pk,
            {
                "item": self.i.pk,
                "health": "ready",
                "version": 0,
                "action": "missing",
                "key": str(uuid4()),
                "place": self.p.pk,
            },
        )
        self.mark(audit, self.i, "missing")
        self.mark(audit, self.i, "qr")
        self.assertIn(REVIEW, preview(self.admin.pk, audit.pk)[1]["counts"])
        self.mark(audit, self.i, "qr")
        self.assertIn(PRESENT, preview(self.admin.pk, audit.pk)[1]["counts"])
        self.i.refresh_from_db()
        self.assertFalse(self.i.missing)
        event.report.refresh_from_db()
        self.assertIsNotNone(event.report.resolution_id)

    def test_missing_and_physical_find_elsewhere_agree(self):
        audit = self.start()
        self.mark(audit, self.i, "missing")
        observe(self.admin.pk, audit.pk, self.i.pk, self.z.pk, "qr", uuid4())
        report = preview(self.admin.pk, audit.pk)[1]
        self.assertEqual(report["rows"][0]["status"], "Найден в другом месте")
        self.assertEqual(len(report["observations"]), 2)

    def test_k24_snapshot_pdf_retry_after_rename(self):
        audit = self.start()
        self.mark(audit, self.i)
        summary = reverse("stocktake_summary", args=[audit.pk])
        digest = self.client.get(summary).context["digest"]
        self.assertEqual(
            self.client.post(summary, {"digest": digest, "partial": "yes"}).status_code,
            302,
        )
        self.p.name = "После обхода"
        self.p.save()
        self.admin.full_name = "Новое имя"
        self.admin.save()
        self.i.name = "Новое название"
        self.i.save()
        audit.refresh_from_db()
        self.assertIn("Стол А", str(audit.snapshot))
        self.assertNotIn("Новое имя", str(audit.snapshot))
        pdf = reverse("stocktake_pdf", args=[audit.pk])
        with patch(
            "inventory.stocktake_views.HTML.write_pdf", side_effect=RuntimeError()
        ):
            self.assertEqual(self.client.get(pdf).status_code, 503)
        document = self.client.get(pdf)
        self.assertEqual(document["Content-Type"], "application/pdf")
        self.assertTrue(document.content.startswith(b"%PDF"))
        self.assertEqual(document.content, self.client.get(pdf).content)
        self.assertContains(
            self.client.get(reverse("stocktake", args=[audit.pk])), "Неполный охват"
        )
        self.assertEqual(self.client.post(summary, {"digest": digest}).status_code, 302)
        self.assertEqual(Stocktake.objects.filter(closed__isnull=False).count(), 1)


class ConcurrentAudits(TransactionTestCase):
    def test_k21_concurrent_overlapping_opens(self):
        admin = user("Администратор", True)
        place = Place.objects.create(
            name="Место", kind=PlaceType.objects.create(name="Стол")
        )
        barrier = Barrier(2)

        def start(n):
            close_old_connections()
            try:
                connections["default"].ensure_connection()
                barrier.wait(timeout=8)
                open_stocktake(admin.pk, str(n), "", [place.pk])
                return True
            except Conflict:
                return False
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(start, range(2)), [True, False])

    def test_k23_simultaneous_close_and_checkout_share_a_boundary(self):
        admin = user("Мастер", True)
        employee = user("Оператор")
        shelf = Place.objects.create(
            name="Стол", kind=PlaceType.objects.create(name="Места")
        )
        item = Item.objects.create(name="Дрель", place=shelf)
        audit = open_stocktake(admin.pk, "Параллельная выдача", "", [shelf.pk])
        observe(admin.pk, audit.pk, item.pk, shelf.pk, "qr", uuid4())
        digest = preview(admin.pk, audit.pk)[2]
        barrier = Barrier(2)

        def compete(action):
            close_old_connections()
            try:
                connections["default"].ensure_connection()
                barrier.wait(timeout=8)
                if action == "take":
                    return record_movement(
                        employee.pk, command(item, Action.TAKE)
                    ).sequence
                try:
                    return close_stocktake(admin.pk, audit.pk, digest, False).snapshot
                except Conflict:
                    return None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            sequence, closed = list(pool.map(compete, ["take", "close"]))
        if closed is None:
            _, _, new_digest = preview(admin.pk, audit.pk)
            closed = close_stocktake(admin.pk, audit.pk, new_digest, False).snapshot
            self.assertGreaterEqual(closed["end"], sequence)
            self.assertEqual(closed["rows"][0]["status"], DEPARTED)
        else:
            self.assertLess(closed["end"], sequence)
            self.assertEqual(closed["rows"][0]["status"], PRESENT)
