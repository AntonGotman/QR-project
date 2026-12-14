from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.testing import create_approved_profile

from .models import Category, Instance, Place
from .test_editing import administrator


class CategoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = administrator("admin")
        cls.employee = get_user_model().objects.create_user(username="employee")
        create_approved_profile(cls.employee)
        grant_employee_permissions(cls.employee)
        cls.root = Category.objects.create(name="Расходники")
        cls.child = Category.objects.create(name="Пломбы", parent=cls.root)
        cls.other = Category.objects.create(name="Запасные части")
        cls.place = Place.objects.create(name="Расходники", number="00000001")
        cls.seal = Instance.objects.create(
            name="Пломба-стяжка", number="00000001", category=cls.child, place=cls.place,
        )
        cls.tape = Instance.objects.create(
            name="Скотч", number="00000002", category=cls.root, place=cls.place,
        )
        cls.drill = Instance.objects.create(name="Дрель", number="00000003", place=cls.place)

    def setUp(self):
        self.client.force_login(self.admin)
        self.worker = Client()
        self.worker.force_login(self.employee)
        self.create = reverse("categories")
        self.edit = reverse("edit_category", args=[self.child.pk])
        self.catalog = reverse("employee_catalog")

    def test_parent_child_unassigned_and_words_match_only_expected_items(self):
        for value, expected in [
            (self.root.pk, [self.seal, self.tape]), (self.child.pk, [self.seal]), ("none", [self.drill]),
        ]:
            result = self.worker.get(self.catalog, {"category": value})
            self.assertEqual(list(result.context["instances"]), expected)
            self.assertFalse(result.context["places"])
        for query in ("пломб стяж", "расход стяж", "пломбы"):
            result = self.worker.get(self.catalog, {"q": query})
            self.assertEqual(list(result.context["instances"]), [self.seal])
        self.assertContains(self.worker.get(self.catalog, {"category": "invalid"}), "Проверьте запрос")

    def test_intersection_and_card_return_keep_filter_sort_and_grid(self):
        params = dict(category=str(self.root.pk), place=self.place.number, availability="available",
                      sort="number-desc", view="grid", q="стяж")
        result = self.worker.get(self.catalog, params)
        self.assertEqual(list(result.context["instances"]), [self.seal])
        card = self.worker.get(reverse("instance_card", args=[self.seal.number]) + "?" + result.context["catalog_query"])
        self.assertContains(card, "Расходники → Пломбы")
        self.assertEqual(parse_qs(urlsplit(card.context["catalog_url"]).query), {k: [v] for k, v in params.items()})
        empty = Place.objects.create(name="Пусто", number="00000004")
        for change in ({"place": empty.number}, {"availability": "unavailable"}, {"category": "none"}):
            self.assertContains(self.worker.get(self.catalog, params | change), "Ничего не найдено")

    def test_employee_cannot_create_move_rename_or_delete(self):
        for url in (self.create, self.edit):
            self.assertEqual(self.worker.get(url).status_code, 403)
            for payload in ({"name": "Новая", "parent": self.other.pk}, {"action": "delete"}):
                self.assertEqual(self.worker.post(url, payload).status_code, 403)
        self.assertEqual(Category.objects.count(), 3)
        self.child.refresh_from_db()
        self.assertEqual(str(self.child), "Расходники → Пломбы")

    def test_normalized_sibling_names_unique_across_roots_but_allowed_in_different_groups(self):
        for name, parent in [("  запасные    ЧАСТИ ", ""), (" ПЛОМБЫ ", self.root.pk)]:
            response = self.client.post(self.create, {"name": name, "parent": parent})
            self.assertContains(response, "уже есть категория")
        self.assertRedirects(self.client.post(self.create, {"name": "Пломбы", "parent": self.other.pk}), self.create)
        self.assertContains(self.client.get(self.create), "Запасные части → Пломбы")

    def test_self_cycle_and_third_level_rejected(self):
        root_url = reverse("edit_category", args=[self.root.pk])
        for url, parent in [(self.edit, self.child), (root_url, self.child), (root_url, self.other),
                            (self.create, self.child), (root_url, self.root)]:
            result = self.client.post(url, {"name": "Ошибка", "parent": parent.pk})
            self.assertTrue(result.context["form"].errors)
        self.assertFalse(Category.objects.filter(name="Ошибка").exists())

    def test_move_requires_current_count_and_keeps_ids_then_rename_updates_path(self):
        data = {"name": "Пломбы", "parent": self.other.pk}
        preview = self.client.post(self.edit, data)
        self.assertContains(preview, "для карточек: 1")
        self.child.refresh_from_db()
        self.assertEqual(self.child.parent, self.root)
        Instance.objects.filter(pk=self.tape.pk).update(category=self.child)
        new = self.client.post(self.edit, data | {"confirm": preview.context["confirmation"]})
        self.assertContains(new, "для карточек: 2")
        self.assertRedirects(self.client.post(self.edit, data | {"confirm": new.context["confirmation"]}), self.create)
        self.assertRedirects(self.client.post(self.edit, data | {"name": "Пломбы  А"}), self.create)
        self.seal.refresh_from_db()
        self.assertEqual(self.seal.category_id, self.child.pk)
        self.assertEqual(str(self.seal.category), "Запасные части → Пломбы А")
        self.assertContains(self.worker.get(self.catalog, {"category": self.root.pk}), "Ничего не найдено")

    def test_only_empty_leaf_can_be_deleted(self):
        payload = {"action": "delete"}
        self.assertContains(self.client.post(self.edit, payload), "Связанных карточек: 1")
        Instance.objects.filter(pk=self.tape.pk).update(category=None)
        root_url = reverse("edit_category", args=[self.root.pk])
        self.assertContains(self.client.post(root_url, payload), "Подкатегорий: 1")
        Instance.objects.filter(pk=self.seal.pk).update(category=None)
        self.assertRedirects(self.client.post(self.edit, payload), self.create)
        self.assertFalse(Category.objects.filter(pk=self.child.pk).exists())

    def test_assign_on_create_preserve_when_omitted_and_clear_with_history(self):
        data = {"name": "Новая", "number": "00000004", "category": self.child.pk}
        self.assertEqual(self.client.post(reverse("create_instance"), data).status_code, 302)
        item = Instance.objects.get(number=data["number"])
        self.assertEqual(item.category, self.child)
        url = reverse("edit_instance", args=[item.number])
        self.client.post(url, {"name": "Новая", "version": 0})
        item.refresh_from_db()
        self.assertEqual(item.category, self.child)
        self.assertEqual(item.description_version, 0)
        self.client.post(url, {"name": "Новая", "category": "", "version": 0})
        item.refresh_from_db()
        self.assertIsNone(item.category)
        self.assertEqual(item.edits.get().changes, [
            {"field": "Категория", "before": "Расходники → Пломбы", "after": "Без категории"},
        ])
