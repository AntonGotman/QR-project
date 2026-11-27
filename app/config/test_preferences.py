from django.conf import settings
from django.test import TestCase
from django.urls import reverse
from accounts.models import User


class PreferencesTests(TestCase):
    def test_system_language_and_manual_override(self):
        page = reverse("login")
        response = self.client.get(page, HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
        self.assertContains(response, '<html lang="en">')
        self.assertContains(response, "Sign in")
        self.assertContains(response, "Register")
        response = self.client.post(reverse("ui_language"), {"language": "ru"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "ru")
        response = self.client.get(page, HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, '<html lang="ru">')
        self.assertContains(response, "Войти")
        self.client.post(reverse("ui_language"), {"language": "system"})
        self.assertContains(self.client.get(page, HTTP_ACCEPT_LANGUAGE="en"), '<html lang="en">')

    def test_settings_and_profile_separate(self):
        user = User.objects.create_user(username="settings-test", email="settings@example.test", status=User.Status.ACTIVE)
        self.client.force_login(user)
        page = self.client.get(reverse("profile"), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(page, "Settings")
        self.assertNotContains(page, 'id="ui-theme"')
        self.assertNotContains(page, 'id="ui-sound"')
        response = self.client.get(reverse("ui_settings"), HTTP_ACCEPT_LANGUAGE="en")
        for label in ("Settings", "Language", "Appearance", "Scanner sound", "Install app"):
            self.assertContains(response, label)
        self.assertContains(response, 'id="ui-theme"')
        self.assertContains(response, 'id="ui-sound"')
        self.assertContains(self.client.get(reverse("scanner"), HTTP_ACCEPT_LANGUAGE="en"), "Choose photo")

    def test_invalid_login_in_english(self):
        response = self.client.post(reverse("login"), {"username": "unknown", "password": "unknown-password"}, HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(response, "Sign-in failed")
        self.assertContains(response, "Unable to sign in. Check your username and password.")
