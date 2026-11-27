import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlsplit

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, close_old_connections, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse
from PIL import Image

from accounts.models import User
from .labels import label_url, parse_label
from .models import Category, Item, Place, PlaceType, UsePeriod
from .services import Action, Conflict, record_movement


def user(login, staff=False):
    return User.objects.create(
        username=login,
        email=f"{login}@example.test",
        full_name=login,
        status=User.Status.ACTIVE,
        is_staff=staff,
    )


def command(item, action, place=None):
    return {
        "key": str(uuid.uuid4()),
        "item": item.pk,
        "version": item.version,
        "action": action,
        "place": place.pk if place else None,
    }


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = user("manager", True)
        cls.employee = user("employee")
        cls.table = PlaceType.objects.create(name="Стол")
        cls.rack = PlaceType.objects.create(name="Стеллаж")
        cls.m1 = Place.objects.create(name="Стол А", kind=cls.table)
        cls.m2 = Place.objects.create(name="Стол Б", kind=cls.table)
        cls.m3 = Place.objects.create(name="Стеллаж", kind=cls.rack)
        cls.zone = Place.objects.create(name="Сдача", kind=cls.table, is_zone=True)
        cls.item = Item.objects.create(name="Дрель")
        cls.other = Item.objects.create(name="Дрель", place=cls.m3)

    def setUp(self):
        self.client.force_login(self.employee)
        self.manager = Client()
        self.manager.force_login(self.admin)

    def scanned_action(self, action, target=None, who=None):
        who = who or self.client
        scan = who.post(reverse("scanner"), {"code": label_url("item", self.item.pk)})
        card = who.get(scan.url)
        prepared = who.post(
            reverse("prepare", args=[self.item.pk]),
            {"ticket": card.context["ticket"], "action": action},
        )
        if target:
            step = who.get(prepared.url)
            return who.post(
                prepared.url,
                {
                    "ticket": step.context["ticket"],
                    "code": label_url("place", target.pk),
                },
            )
        return prepared

    def test_catalog_shows_items_until_search_or_filter_is_applied(self):
        archived = Item.objects.create(name="Списанная дрель", archived=True)
        page = reverse("workspace")
        for params in ({}, {"q": "  "}):
            response = self.client.get(page, params)
            self.assertContains(response, str(self.item))
            self.assertContains(response, str(self.other))
            self.assertNotContains(response, str(archived))
            self.assertNotContains(response, "Сбросить фильтры")
            self.assertFalse(response.context["locations"])

        filtered = self.client.get(page, {"place": self.m3.pk})
        self.assertContains(filtered, str(self.other))
        self.assertNotContains(filtered, str(self.item))
        self.assertContains(filtered, f'href="{page}">Сбросить фильтры</a>')
        self.assertContains(self.client.get(page), str(self.item))

        empty = self.client.get(page, {"q": "несуществующая дрель"})
        self.assertContains(empty, "Ничего не найдено")
        self.assertNotContains(empty, str(self.item))

    def test_place_history_keeps_departures_and_renames_for_managers(self):
        target = reverse("edit_place", args=[self.m1.pk])
        self.manager.post(target, {"name": "Новое место", "type_name": "Стол"})
        record_movement(self.employee.pk, command(self.item, Action.PLACE, self.m1))
        self.item.refresh_from_db()
        record_movement(self.employee.pk, command(self.item, Action.TAKE))
        page = reverse("place", args=[self.m1.pk])
        manager = self.manager.get(page)
        self.assertEqual(len(manager.context["events"]), 3)
        self.assertContains(manager, "Стол А → Новое место")
        self.assertNotContains(self.client.get(page), "История места")

    def test_full_cycle_retry_and_two_same_names(self):
        for action, target in [
            (Action.PLACE, self.m1),
            (Action.TAKE, None),
            (Action.RETURN, self.m2),
        ]:
            confirm = self.scanned_action(action, target)
            self.assertEqual(self.client.get(confirm.url).status_code, 200)
            receipt = self.client.post(confirm.url)
            self.assertEqual(receipt.status_code, 302)
            self.assertEqual(self.client.post(confirm.url).url, receipt.url)
            self.assertContains(self.client.get(receipt.url), "Операция записана")
            if action == Action.TAKE:
                self.assertContains(self.client.get(reverse("mine")), str(self.item))
                self.assertNotContains(
                    self.client.get(reverse("place", args=[self.m1.pk])), str(self.item)
                )
                self.assertContains(self.manager.get(reverse("in_use")), "В работе с")
                self.assertEqual(self.client.get(reverse("in_use")).status_code, 403)
        self.item.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.item.place, self.m2)
        self.assertEqual(self.other.place, self.m3)
        self.assertNotContains(self.client.get(reverse("mine")), str(self.item))
        self.assertContains(
            self.client.get(reverse("place", args=[self.m2.pk])),
            str(self.item),
            count=1,
        )
        self.assertEqual(self.item.events.count(), 3)
        self.assertIsNotNone(self.item.periods.get().ended_at)
        self.assertIsNone(self.item.period_id)
        self.assertIsNone(self.item.holder_id)
        found = self.client.get(reverse("workspace"), {"q": "дрель"})
        self.assertContains(found, str(self.item))
        self.assertContains(found, str(self.other))
        filtered = self.client.get(
            reverse("workspace"), {"place": self.m2.pk, "state": "available"}
        )
        self.assertNotContains(filtered, str(self.other))
        self.assertContains(filtered, str(self.item))
        self.assertNotContains(
            self.client.get(reverse("item", args=[self.item.pk])), "История экземпляра"
        )
        self.assertContains(
            self.manager.get(reverse("item", args=[self.item.pk])), "История экземпляра"
        )

    def test_scanner_types_permissions_search_and_stable_label(self):
        uri = label_url("item", self.item.pk)
        external = urlsplit(uri).path
        self.assertRedirects(
            Client().get(external), reverse("scanner"), fetch_redirect_response=False
        )
        card = reverse("item", args=[self.item.pk])
        self.assertContains(self.client.get(card), "Сканировать предмет для операции")
        self.assertEqual(
            self.client.post(
                reverse("prepare", args=[self.item.pk]), {"action": "take"}
            ).status_code,
            403,
        )
        scan = self.scanned_action(Action.PLACE)
        step = self.client.get(scan.url).context["ticket"]
        for value in [uri, "other-system", label_url("place", 123456)]:
            res = self.client.post(scan.url, {"ticket": step, "code": value})
            self.assertContains(res, "Сканируйте место")
            self.assertEqual(res.context["ticket"], step)
            self.assertTrue(res.context["error"])
        self.assertContains(
            self.client.post(
                scan.url, {"ticket": step, "code": label_url("place", self.zone.pk)}
            ),
            "Выберите обычное место",
        )
        self.assertEqual(
            self.manager.post(scan.url, {"ticket": step, "code": uri}).status_code, 403
        )
        self.assertRedirects(
            self.client.post(
                reverse("scanner"), {"code": label_url("place", self.m1.pk)}
            ),
            reverse("place", args=[self.m1.pk]),
        )
        for entity, obj in (("item", self.item), ("place", self.m1)):
            url = reverse("label_svg_" + entity, args=[obj.pk])
            image = self.manager.get(url)
            self.assertEqual(image["Content-Type"], "image/svg+xml")
            self.assertEqual(self.manager.get(url).content, image.content)
        self.assertEqual(self.client.get(reverse("new_item")).status_code, 403)
        self.assertEqual(self.client.get(reverse("journal")).status_code, 403)
        self.assertContains(
            self.client.get(reverse("workspace"), {"q": f"П-{self.item.pk}"}),
            str(self.item),
        )

    def test_printed_identifiers_follow_the_selected_object(self):
        item = Item.objects.create(name="Комплект", public_number=42)
        place = Place.objects.create(name="Зона сдачи", kind=self.table, public_number=5_000_000_042)
        for entity, obj, caption in (("item", item, "ПРЕДМЕТ"), ("place", place, "МЕСТО")):
            number = obj.printed_number
            page = self.manager.get(reverse("label_" + entity, args=[obj.pk]))
            self.assertContains(page, f"ID {number[:6]}</strong>")
            self.assertContains(page, '<strong>0042</strong>')
            self.assertContains(page, f'aria-label="{caption}"')
            self.assertEqual(parse_label(label_url("catalog", number)), (entity, obj.pk))
            self.assertEqual(parse_label(label_url(entity, obj.pk)), (entity, obj.pk))
            for query in (number, f"ID {number}"):
                results = self.client.get(reverse("workspace"), {"q": query})
                self.assertEqual(len(results.context["items"]) + len(results.context["locations"]), 1)
                self.assertContains(results, str(obj))

    def test_number_allocation_retries_collision_and_preserves_number_on_edit(self):
        with patch("inventory.models.secrets.randbelow", side_effect=[self.item.public_number, 43]):
            item = Item.objects.create(name="Комплект")
        item.name = "Новое название"
        item.save()
        self.assertEqual(Item.objects.get(pk=item.pk).printed_number, "0000000043")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Place.objects.create(public_number=item.public_number, name="Зона", kind=self.table)

    def test_admin_creates_kit_photo_and_edits_description(self):
        self.assertFalse(self.manager.get(reverse("new_item")).context["form"].is_bound)
        raw = BytesIO()
        Image.new("RGB", (40, 60), "green").save(raw, format="PNG")
        post = {
            "name": "Набор",
            "kind": "kit",
            "description": "Дрель и свёрла",
            "mode": "any",
            "revision": "0",
        }
        res = self.manager.post(
            reverse("new_item"),
            {
                **post,
                "picture": SimpleUploadedFile(
                    "set.png", raw.getvalue(), content_type="image/png"
                ),
            },
        )
        self.assertEqual(res.status_code, 302)
        kit = Item.objects.get(name="Набор")
        self.assertEqual(kit.kind, Item.Kind.KIT)
        self.assertIsNone(kit.place_id)
        self.assertEqual(
            self.client.get(reverse("picture", args=[kit.pk]))["Content-Type"],
            "image/jpeg",
        )
        with self.assertRaises(Conflict):
            record_movement(self.employee.pk, command(kit, Action.TAKE))
        updated = {
            **post,
            "revision": kit.catalog_revision,
            "description": "Дрель и два сверла",
        }
        self.manager.post(reverse("edit_item", args=[kit.pk]), updated)
        kit.refresh_from_db()
        self.assertEqual(kit.description, updated["description"])
        record_movement(self.employee.pk, command(kit, Action.PLACE, self.m1))
        kit.refresh_from_db()
        record_movement(self.employee.pk, command(kit, Action.TAKE))
        self.assertEqual(UsePeriod.objects.filter(item=kit).count(), 1)

    def test_bulk_preview_and_no_inheritance(self):
        parent = Category.objects.create(name="Каталог")
        sub = Category.objects.create(name="Вложенная", parent=parent)
        Item.objects.filter(pk=self.item.pk).update(category=parent, place=self.m1)
        Item.objects.filter(pk=self.other.pk).update(category=sub)
        settings = {
            "category": parent.pk,
            "mode": "selected",
            "types": [self.table.pk],
            "places": [self.m3.pk],
        }
        url = reverse("bulk_rules")
        preview = self.manager.post(url, settings)
        self.assertEqual(list(preview.context["items"]), [self.item])
        self.manager.post(url, {**settings, "preview": preview.context["preview"]})
        self.item.refresh_from_db()
        self.other.refresh_from_db()
        self.assertTrue(all(self.item.permits(p) for p in (self.m1, self.m2, self.m3)))
        self.assertTrue(self.other.unrestricted)
        settings.update(descend="on", types=[], places=[self.m2.pk])
        preview = self.manager.post(url, settings)
        new = Item.objects.create(name="Новая дрель", category=sub)
        stale = self.manager.post(
            url, {**settings, "preview": preview.context["preview"]}
        )
        self.assertEqual(stale.status_code, 200)
        self.assertTrue(Item.objects.get(pk=self.item.pk).permits(self.m1))
        self.manager.post(url, {**settings, "preview": stale.context["preview"]})
        self.item.refresh_from_db()
        new.refresh_from_db()
        self.assertFalse(new.unrestricted)
        self.assertFalse(self.item.permits(self.m1))
        self.assertEqual(self.item.place, self.m1)
        later = Item.objects.create(name="Добавлена позже", category=sub)
        self.assertTrue(later.unrestricted)
        with self.assertRaises(Conflict):
            record_movement(self.employee.pk, command(self.item, Action.MOVE, self.m1))
        result = self.manager.post(
            reverse("edit_category", args=[parent.pk]),
            {"name": "Каталог", "parent": sub.pk},
        )
        self.assertContains(result, "своего потомка")
        self.assertIsNone(Category.objects.get(pk=parent.pk).parent)
        self.manager.post(
            reverse("edit_item", args=[later.pk]),
            {
                "name": later.name,
                "category": parent.pk,
                "mode": "any",
                "kind": "single",
                "revision": later.catalog_revision,
            },
        )
        later.refresh_from_db()
        self.assertTrue(later.permits(self.m3))

    def test_placement_denial_admin_override_and_atomic_return(self):
        self.item.unrestricted = False
        self.item.place = self.m1
        self.item.save()
        self.item.allowed_places.add(self.m1)
        record_movement(self.employee.pk, command(self.item, Action.TAKE))
        self.item.refresh_from_db()
        with self.assertRaises(Conflict):
            record_movement(
                self.employee.pk, command(self.item, Action.RETURN, self.m2)
            )
        self.item.refresh_from_db()
        self.assertEqual(self.item.holder_id, self.employee.pk)
        self.assertIsNone(self.item.period.ended_at)
        panel = reverse("account", args=[self.employee.pk])
        self.assertContains(self.manager.get(panel), str(self.item))
        self.manager.post(
            panel, {"action": "block", "reason": "Возврат при блокировке"}
        )
        self.item.refresh_from_db()
        self.assertEqual(self.item.holder_id, self.employee.pk)
        self.assertEqual(self.client.get(reverse("mine")).status_code, 403)
        confirm = self.scanned_action(Action.ADMIN_RETURN, self.m2, self.manager)
        self.assertEqual(self.manager.post(confirm.url).status_code, 409)
        receipt = self.manager.post(confirm.url, {"reason": "Фактически принят на М2"})
        self.assertEqual(receipt.status_code, 302)
        self.assertEqual(
            self.manager.post(confirm.url, {"reason": "Фактически принят на М2"}).url,
            receipt.url,
        )
        self.assertEqual(
            self.manager.post(
                confirm.url, {"reason": "Изменённая причина"}
            ).status_code,
            409,
        )
        self.item.refresh_from_db()
        self.assertEqual(self.item.place, self.m2)
        event = self.item.events.first()
        self.assertEqual(event.before["holder"], self.employee.pk)
        self.assertEqual(event.actor_id, self.admin.pk)
        self.assertTrue(event.reason)
        self.assertFalse(self.item.permits(self.m2))

    def test_database_invariant(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Item.objects.filter(pk=self.other.pk).update(holder=self.employee)


class SimultaneousCheckoutTests(TransactionTestCase):
    def setUp(self):
        self.a = user("first")
        self.b = user("second")
        place = Place.objects.create(
            name="Полка", kind=PlaceType.objects.create(name="Стеллаж")
        )
        self.item = Item.objects.create(name="Дрель", place=place)

    def run_pair(self, actors, commands):
        barrier = Barrier(2)

        def checkout(actor, intent):
            close_old_connections()
            try:
                connections["default"].ensure_connection()
                barrier.wait(timeout=8)
                return record_movement(actor, intent).pk
            except Conflict:
                return None
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(checkout, actors, commands))

    def test_simultaneous_catalog_creations_get_distinct_numbers(self):
        barrier = Barrier(2)
        kind_id = self.item.place.kind_id

        def create(entity):
            try:
                barrier.wait(timeout=8)
                if entity == "item":
                    return Item.objects.create(name="Дрель").printed_number
                return Place.objects.create(name="Полка", kind_id=kind_id).printed_number
            finally:
                connections["default"].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            numbers = list(pool.map(create, ("item", "place")))
        self.assertEqual(len(set(numbers)), 2)
        self.assertTrue(all(len(number) == 10 for number in numbers))

    def test_k08_two_connections_one_holder(self):
        result = self.run_pair(
            [self.a.pk, self.b.pk],
            [command(self.item, Action.TAKE), command(self.item, Action.TAKE)],
        )
        self.assertEqual(result.count(None), 1)
        self.item.refresh_from_db()
        self.assertIn(self.item.holder_id, [self.a.pk, self.b.pk])
        self.assertIsNone(self.item.place_id)
        self.assertEqual(self.item.periods.count(), 1)
        self.assertEqual(self.item.events.count(), 1)

    def test_concurrent_replay_returns_one_receipt(self):
        intent = command(self.item, Action.TAKE)
        result = self.run_pair([self.a.pk, self.a.pk], [intent, intent])
        self.assertIsNotNone(result[0])
        self.assertEqual(result[0], result[1])
        self.assertEqual(self.item.events.count(), 1)
