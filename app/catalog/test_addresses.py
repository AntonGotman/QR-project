from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.testing import create_approved_profile
from movements.models import MovementEvent
from movements.scan import TAKE_SCAN

from .addresses import PlaceTree
from .labels import ITEM, PLACE, label_value
from .models import Instance, Place
from .test_editing import administrator


def location(index, name, parent=None):
    return Place.objects.create(number=f"{index:08}", name=name, parent=parent)


def edit_url(place):
    return reverse("edit_place", args=[place.number])


class AddressTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = administrator("owner")
        cls.user = get_user_model().objects.create_user(username="worker")
        create_approved_profile(cls.user)
        grant_employee_permissions(cls.user)
        cls.store = location(1, "Основной склад")
        cls.zone = location(2, "Зона А", cls.store)
        cls.cabinet = location(3, "Тумба №4", cls.zone)
        cls.drawer = location(4, "Ящик №2", cls.cabinet)
        cls.other = location(5, "Тумба №7", cls.zone)
        cls.second = location(6, "Ящик №2", cls.other)
        cls.drill = Instance.objects.create(name="Дрель", number=cls.drawer.number, place=cls.drawer)
        cls.tape = Instance.objects.create(name="Скотч", number="00000005", place=cls.cabinet)
        cls.path = "Основной склад → Зона А → Тумба №4 → Ящик №2"

    def setUp(self):
        self.client.force_login(self.admin)
        self.worker = Client()
        self.worker.force_login(self.user)
        self.catalog = reverse("employee_catalog")
        self.scanner = reverse("scanner")

    def test_search_distinguishes_drawers_and_preserves_direct_scope_and_grid(self):
        result = self.worker.get(self.catalog, {"q": "ящик №2"})
        self.assertContains(result, self.path)
        self.assertContains(result, self.path.replace("№4", "№7"))
        result = self.worker.get(self.catalog, {"q": "склад №4 ящ"})
        self.assertEqual(list(result.context["places"]), [self.drawer])
        self.assertEqual(list(result.context["instances"]), [self.drill])
        query = {"place": self.cabinet.number, "view": "grid"}
        result = self.worker.get(self.catalog, query)
        self.assertCountEqual(result.context["instances"], [self.drill, self.tape])
        self.assertCountEqual(result.context["places"], [self.cabinet, self.drawer])
        result = self.worker.get(self.catalog, {**query, "direct": "1"})
        self.assertEqual(list(result.context["instances"]), [self.tape])
        self.assertEqual(list(result.context["places"]), [self.cabinet])
        register = reverse("place_register", args=[self.cabinet.number])
        page = self.worker.get(register + "?" + result.context["catalog_query"])
        self.assertEqual(page.context["catalog_url"], result.context["catalog_url"])
        self.assertIn("direct=1", page.context["catalog_url"])
        self.assertIn("view=grid", page.context["catalog_url"])

    def test_deep_register_direct_or_branch_with_constant_number_of_queries(self):
        url = reverse("place_register", args=[self.cabinet.number])
        page = self.worker.get(url)
        self.assertEqual(list(page.context["instances"]), [self.tape])
        self.assertEqual(page.context["children"], [self.drawer])
        with CaptureQueriesContext(connection) as small:
            page = self.worker.get(url, {"contents": "all"})
        self.assertContains(page, self.path)
        self.assertCountEqual(page.context["instances"], [self.tape, self.drill])
        parent = self.drawer
        for n in range(10, 25):
            parent = location(n, f"Полка {n}", parent)
            Instance.objects.create(name="Ключ", number=parent.number, place=parent)
        with CaptureQueriesContext(connection) as deep:
            page = self.worker.get(url, {"contents": "all"})
        self.assertEqual(len(deep), len(small))
        self.assertEqual(len(page.context["instances"]), 17)
        self.assertContains(page, "Полка 23 → Полка 24")

    def test_create_nested_and_reject_employee_desk_self_and_descendant(self):
        desk = Place.objects.create(name="Стол", number="00000007", inspection_desk=True)
        data = {"name": "Коробка", "number": "00000008", "parent": self.drawer.pk}
        create = reverse("create_place")
        self.assertEqual(self.worker.post(create, data).status_code, 403)
        self.assertEqual(self.worker.post(edit_url(self.cabinet), data).status_code, 403)
        self.assertEqual(self.client.post(edit_url(desk), data).status_code, 404)
        self.assertEqual(self.client.post(create, data).status_code, 302)
        box = Place.objects.get(number=data["number"])
        self.assertEqual(box.parent, self.drawer)
        for parent in [box, self.cabinet, self.drawer, desk]:
            response = self.client.post(edit_url(self.cabinet), {"version": 0, "name": "X", "parent": parent.pk})
            self.assertIn("parent", response.context["form"].errors)
        self.assertFalse(self.cabinet.edits.exists())

    def scan(self, kind, record):
        return self.worker.post(self.scanner, {"code": label_value(kind, record.number)})

    def return_to(self, destination):
        self.scan(ITEM, self.drill)
        self.worker.post(reverse("take_instance", args=[self.drill.number]), {"key": self.worker.session[TAKE_SCAN]["key"]})
        url = self.worker.post(reverse("start_return", args=[self.drill.number])).url
        self.worker.post(url, {"code": label_value(PLACE, destination.number)})
        self.worker.post(url, {"code": label_value(ITEM, self.drill.number)})
        self.assertContains(self.worker.get(url), PlaceTree().paths[destination.pk])
        self.worker.post(url + "confirm/", {"place": destination.number})
        self.drill.refresh_from_db()
        self.assertEqual(self.drill.place_id, destination.pk)

    def test_scanning_place_clears_take_and_return_targets_exact_node(self):
        self.scan(ITEM, self.drill)
        self.assertRedirects(self.scan(PLACE, self.cabinet), reverse("place_register", args=[self.cabinet.number]))
        self.assertNotIn(TAKE_SCAN, self.worker.session)
        self.return_to(self.cabinet)
        self.return_to(self.drawer)
        self.assertEqual(MovementEvent.objects.count(), 4)

    def test_move_rechecks_counts_rename_preserves_label_and_movement_history(self):
        code = label_value(PLACE, self.drawer.number)
        self.return_to(self.drawer)
        history = list(MovementEvent.objects.values())
        new = location(9, "Резерв")
        url = edit_url(self.cabinet)
        data = {"name": self.cabinet.name, "version": 0, "parent": new.pk}
        preview = self.client.post(url, data)
        self.assertContains(preview, "Вложенных мест: 1 · Экземпляров: 2")
        self.assertContains(preview, "Резерв → Тумба №4")
        self.assertEqual(PlaceTree().paths[self.drawer.pk], self.path)
        Instance.objects.create(number="00000009", name="Молоток", place=self.drawer)
        repeat = self.client.post(url, {**data, "confirm_move": preview.context["move"]["signature"]})
        self.assertContains(repeat, "Экземпляров: 3")
        result = self.client.post(url, {**data, "confirm_move": repeat.context["move"]["signature"]})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(self.cabinet.edits.get().changes[0]["field"], "Находится в")
        self.client.post(edit_url(new), {"name": "Запас", "version": 0})
        register = self.worker.post(self.scanner, {"code": code}, follow=True)
        self.assertContains(register, "Запас → Тумба №4 → Ящик №2")
        self.assertEqual(register.context["place"].pk, self.drawer.pk)
        self.assertEqual(list(MovementEvent.objects.values()), history)


class ConcurrentMoves(TransactionTestCase):
    def test_opposite_confirmations_cannot_form_cycle(self):
        a, b = location(1, "А"), location(2, "Б")
        ready = Barrier(2, timeout=8)

        def move(pair):
            client, child, parent = pair
            try:
                data = {"name": child.name, "version": 0, "parent": parent.pk}
                preview = client.post(edit_url(child), data)
                data["confirm_move"] = preview.context["move"]["signature"]
                ready.wait()
                return client.post(edit_url(child), data).status_code
            finally:
                connections.close_all()

        first, second = Client(), Client()
        first.force_login(administrator("one"))
        second.force_login(administrator("two"))
        with ThreadPoolExecutor(2) as pool:
            statuses = list(pool.map(move, [(first, a, b), (second, b, a)]))
        self.assertCountEqual(statuses, [302, 200])
        self.assertEqual(Place.objects.filter(parent=None).count(), 1)
        self.assertEqual(len(PlaceTree().paths), 2)
