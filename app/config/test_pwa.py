from io import BytesIO

from django.test import SimpleTestCase
from django.urls import reverse
from PIL import Image


class PwaTests(SimpleTestCase):
    def test_manifest_and_icons(self):
        response = self.client.get(reverse("app_manifest"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["display"], "standalone")
        for size in (192, 512):
            icon = self.client.get(reverse("app_icon", args=[size]))
            with Image.open(BytesIO(icon.content)) as image:
                self.assertEqual(image.size, (size, size))
        self.assertEqual(self.client.get(reverse("app_icon", args=[100])).status_code, 404)

    def test_worker_has_no_personal_data_cache(self):
        response = self.client.get(reverse("app_worker"))
        self.assertContains(response, "fetch(event.request)")
        self.assertNotContains(response, "caches.open")
        self.assertNotContains(response, "cache.put")
