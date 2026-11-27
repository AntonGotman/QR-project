from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from .models import Item


class CatalogPolishTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="polish", email="polish@example.test", status=User.Status.ACTIVE)
        self.client.force_login(self.user)

    def test_pagination_and_recent_permissions(self):
        records = [Item.objects.create(name=f"Предмет {i:02d}") for i in range(35)]
        archived = Item.objects.create(name="Списанный", archived=True)
        result = self.client.get(reverse("workspace"), {"q": "Предмет", "page": 2})
        self.assertEqual(len(result.context["items"]), 5)
        self.assertEqual(result.context["item_page"].paginator.count, 35)
        url = reverse("recent_items")
        params = {"ids": f"{records[1].pk},{archived.pk},{records[0].pk}"}
        self.assertEqual([entry["url"] for entry in self.client.get(url, params).json()],
                         [reverse("item", args=[records[1].pk]), reverse("item", args=[records[0].pk])])
        self.user.finish_required = True
        self.user.save(update_fields=["finish_required"])
        self.assertEqual(self.client.get(url, params).status_code, 403)

    def test_recent_panel_is_separate_from_search_and_sort_uses_search_form(self):
        Item.objects.create(name="Grid item")
        page = self.client.get(reverse("workspace"), {"layout": "grid"})
        html = page.content.decode()
        self.assertLess(html.index('class="catalog-workspace"'), html.index('id="catalog-form"'))
        self.assertLess(html.index("</form>", html.index('id="catalog-form"')), html.index('<aside id="recent-items"'))
        self.assertContains(page, 'id="catalog-sort" form="catalog-form"')
        self.assertGreater(html.index('id="catalog-sort"'), html.index('class="catalog-results"'))
        self.assertLess(html.index('id="catalog-form"'), html.index('id="recent-items"'))
        self.assertLess(html.index('id="recent-items"'), html.index('id="catalog-items"'))
        self.assertContains(page, 'item-grid-view')
        self.assertContains(page, 'id="recent-items"', count=1)
