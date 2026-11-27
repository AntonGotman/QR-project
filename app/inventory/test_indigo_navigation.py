from django.test import TestCase
from django.urls import reverse
from accounts.models import User


class IndigoSearchScannerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="indigo_worker", email="indigo@example.test", status=User.Status.ACTIVE,
        )
        self.client.force_login(self.user)

    def test_search_empty_and_filtered_titles(self):
        page = reverse("workspace")
        initial = self.client.get(page)
        self.assertContains(initial, "<h1>Каталог мастерской</h1>", html=True)
        self.assertNotContains(initial, "<h2>Каталог</h2>", html=True)
        self.assertContains(initial, "Каталог пока пуст")
        self.assertNotContains(initial, 'placeholder="Дрель или 4287510042"')
        searched = self.client.get(page, {"q": "неизвестный"})
        self.assertContains(searched, "<h2>Результаты поиска</h2>", html=True)
        self.assertContains(searched, "Ничего не найдено")

    def test_scanner_back_keeps_query_after_bad_scan(self):
        target = reverse("workspace") + "?q=drill"
        response = self.client.get(reverse("scanner"), HTTP_REFERER="http://testserver" + target)
        self.assertEqual(response.context["return_to"], target)
        response = self.client.post(reverse("scanner"), {"code": "invalid", "return_to": target})
        self.assertEqual(response.context["return_to"], target)

    def test_scanner_back_rejects_external_url(self):
        for url in ("https://example.test/", "//example.test/", reverse("logout")):
            response = self.client.post(reverse("scanner"), {"code": "invalid", "return_to": url})
            self.assertEqual(response.context["return_to"], reverse("profile"))

    def test_empty_transfer_list_has_separate_header_and_content(self):
        response = self.client.get(reverse("transfers"))
        self.assertContains(response, 'class="heading transfers-heading"')
        self.assertContains(response, 'class="transfers-content"')
        self.assertContains(response, "Передать предметы")
        self.assertContains(response, "Передач пока нет.")
