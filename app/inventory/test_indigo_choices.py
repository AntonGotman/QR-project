from django.test import TestCase
from django.urls import reverse
from accounts.models import User


class IndigoChoiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="choice_admin",
            email="choice@example.test", status=User.Status.ACTIVE, is_staff=True)
        self.client.force_login(self.user)

    def test_catalog_keeps_native_selects_and_shared_assets(self):
        response = self.client.get(reverse("workspace"), {"sort": "number"})
        self.assertContains(response, 'name="sort"')
        self.assertContains(response, 'name="category"')
        self.assertContains(response, 'name="place"')
        self.assertContains(response, 'name="state"')
        self.assertContains(response, "choices.js")
        self.assertContains(response, "choices.css")

    def test_item_form_keeps_multiple_selection(self):
        response = self.client.get(reverse("new_item"))
        self.assertContains(response, 'name="types"')
        self.assertContains(response, 'name="places"')
        self.assertContains(response, "multiple")

    def test_camera_selector_remains_native(self):
        self.assertContains(self.client.get(reverse("scanner")), 'id="camera-device"')
