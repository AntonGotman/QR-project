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

    def test_indigo_choices_are_available_before_and_after_login(self):
        url = reverse("ui_settings")
        for language in ("ru", "en"):
            response = self.client.get(url, HTTP_ACCEPT_LANGUAGE=language)
            self.assertContains(response, "choices.js")
            self.assertContains(response, "choices.css")
            self.assertContains(response, 'id="ui-language"')
            self.assertContains(response, 'id="ui-theme"')
            self.assertNotContains(response, "data-native-select")
        user = User.objects.create_user(username="choices-test", email="choices@example.test", status=User.Status.ACTIVE)
        self.client.force_login(user)
        self.assertContains(self.client.get(url), "choices.js")
        self.assertContains(self.client.get(reverse("scanner")), 'id="camera-device"')

    def test_guest_language_picker_returns_to_auth_page(self):
        for name in ("login", "register"):
            response = self.client.get(reverse(name))
            self.assertContains(response, 'id="auth-language"')
            self.assertContains(response, 'class="auth-language-switch"')
            self.assertNotContains(response, '<select name="language"')
            self.assertNotContains(response, 'class="guest-settings"')
            self.assertNotContains(response, 'id="ui-theme"')
            self.assertContains(response, "choices.js")
            result = self.client.post(reverse("ui_language"), {"language": "en", "return_page": name})
            self.assertRedirects(result, reverse(name))
        result = self.client.post(reverse("ui_language"), {
            "language": "ru", "return_page": "login", "login_next": "/workspace/?q=drill"
        })
        self.assertRedirects(result, reverse("login") + "?next=%2Fworkspace%2F%3Fq%3Ddrill")
        result = self.client.post(reverse("ui_language"), {
            "language": "en", "return_page": "login", "login_next": "https://example.test/"
        })
        self.assertRedirects(result, reverse("login"))

    def test_guest_switch_reflects_effective_language_and_submits_opposite(self):
        url = reverse("login")
        for browser_language, checked, opposite in (("ru", "false", "en"), ("en", "true", "ru")):
            self.client.cookies.pop(settings.LANGUAGE_COOKIE_NAME, None)
            page = self.client.get(url, HTTP_ACCEPT_LANGUAGE=browser_language)
            self.assertContains(page, f'role="switch" aria-label="English" aria-checked="{checked}"')
            self.assertContains(page, f'name="language" value="{opposite}"')
            self.client.post(reverse("ui_language"), {"language": opposite, "return_page": "login"})
            page = self.client.get(url, HTTP_ACCEPT_LANGUAGE=browser_language)
            self.assertContains(page, f'<html lang="{opposite}">')
            self.assertContains(page, f'aria-checked="{str(opposite == "en").lower()}"')

    def test_guest_ajax_language_switch_returns_json_not_redirect(self):
        url = reverse("ui_language")
        response = self.client.post(url, {"language": "en", "return_page": "login"},
                                    HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"language": "en"})
        self.assertEqual(response.cookies[settings.LANGUAGE_COOKIE_NAME].value, "en")
        self.assertNotIn("Location", response)
        page = self.client.get(reverse("login"))
        self.assertContains(page, 'data-lang-ru="Вход в систему" data-lang-en="Sign in"')
        self.assertContains(page, 'data-lang-ru="Логин" data-lang-en="Username"')
        self.assertContains(page, 'data-lang-ru="Пароль" data-lang-en="Password"')
        response = self.client.post(url, {"language": "ru"}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.json(), {"language": "ru"})
        response = self.client.post(url, {"language": "invalid"}, HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 400)
