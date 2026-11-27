from django.test import TestCase
from django.urls import reverse


class IndigoAuthFormTests(TestCase):
    def test_login_registration_button_and_no_subtitle(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, "Зарегистрироваться")
        self.assertNotContains(response, "QR-учёт оборудования")
        self.assertContains(response, "auth-register")

    def test_invalid_login_uses_alert(self):
        response = self.client.post(reverse("login"), {
            "username": "not-existing", "password": "not-a-real-password",
        })
        self.assertContains(response, "Вход не выполнен")
        self.assertContains(response, "Не удалось войти. Проверьте логин и пароль.")

    def test_registration_error_markup(self):
        response = self.client.post(reverse("register"), {
            "full_name": "321", "username": "abc",
            "birth_date": "2000-02-18", "email": "ui@example.test",
        })
        self.assertContains(response, 'id="id_full_name_error"')
        self.assertContains(response, 'data-code="invalid_name"')
        self.assertContains(response, 'data-code="username_too_short"')
        self.assertContains(response, 'aria-invalid="true"')
