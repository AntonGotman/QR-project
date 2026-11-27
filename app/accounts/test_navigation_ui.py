from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class IndigoNavigationTests(TestCase):
    def setUp(self):
        self.person = User.objects.create_user(
            username="uiworker", email="uiworker@example.test",
            full_name="UI worker", status=User.Status.ACTIVE,
        )

    def check_links(self, response, visible, hidden):
        for name in visible:
            self.assertContains(response, f'href="{reverse(name)}"')
        for name in hidden:
            self.assertNotContains(response, f'href="{reverse(name)}"')

    def test_guest_has_no_work_menu(self):
        response = self.client.get(reverse("login"))
        self.assertNotContains(response, 'id="app-nav"')
        self.assertNotContains(response, 'id="menu-toggle"')
        self.check_links(response, ["register"], ["scanner", "workspace", "mine", "people"])

    def test_worker_and_manager_navigation(self):
        self.client.force_login(self.person)
        normal = ["scanner", "workspace", "mine", "transfers", "notices", "profile"]
        management = ["people", "directory", "stocktakes", "in_use", "journal", "problems", "archive"]
        self.check_links(self.client.get(reverse("profile")), normal, management)
        self.person.is_staff = True
        self.person.save(update_fields=["is_staff"])
        self.check_links(self.client.get(reverse("profile")), normal + management, [])

    def test_limited_manager_has_no_management_links(self):
        self.person.is_staff = True
        self.person.finish_required = True
        self.person.save(update_fields=["is_staff", "finish_required"])
        self.client.force_login(self.person)
        response = self.client.get(reverse("profile"))
        self.check_links(response, ["scanner", "mine", "notices", "profile"],
                         ["workspace", "transfers", "people", "directory", "stocktakes", "journal", "archive"])
        self.assertContains(response, "Сканер для возврата")

    def test_waiting_and_blocked_can_see_personal_qr_not_work_menu(self):
        self.client.force_login(self.person)
        for status in (User.Status.WAITING, User.Status.BLOCKED):
            with self.subTest(status=status):
                self.person.status = status
                self.person.save(update_fields=["status"])
                response = self.client.get(reverse("profile"))
                self.assertContains(response, reverse("personal_qr"))
                self.check_links(response, ["profile"], ["scanner", "workspace", "mine", "transfers", "notices", "people"])
                if status == User.Status.BLOCKED:
                    self.assertNotContains(response, "Изменить фото")
