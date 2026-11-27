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

    def test_notices_follow_mine_and_logout_only_in_profile(self):
        for staff in (False, True):
            self.person.is_staff = staff
            self.person.save(update_fields=["is_staff"])
            self.client.force_login(self.person)
            profile = self.client.get(reverse("profile"))
            html = profile.content.decode()
            nav = html.split('id="app-nav"', 1)[1].split("</nav>", 1)[0]
            self.assertLess(nav.index(f'href="{reverse("mine")}"'), nav.index('id="inbox"'))
            self.assertLess(nav.index('id="inbox"'), nav.index(f'href="{reverse("transfers")}"'))
            self.assertNotIn(reverse("logout"), nav)
            self.assertContains(profile, 'class="danger logout-button"')
            self.assertContains(profile, f'action="{reverse("logout")}"')
            self.assertNotContains(self.client.get(reverse("workspace")), f'action="{reverse("logout")}"')

    def test_restricted_profiles_can_sign_out(self):
        for status in (User.Status.WAITING, User.Status.BLOCKED):
            self.person.status = status
            self.person.save(update_fields=["status"])
            self.client.force_login(self.person)
            self.assertContains(self.client.get(reverse("profile")), f'action="{reverse("logout")}"')
            self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))

    def test_no_bottom_navigation(self):
        self.client.force_login(self.person)
        for page in ("profile", "workspace", "scanner"):
            response = self.client.get(reverse(page))
            self.assertNotContains(response, 'id="bottom-nav"')
            self.assertNotContains(response, "has-bottom-nav")
            self.assertContains(response, 'id="app-nav"')

    def test_avatar_editor_is_available_only_to_permitted_users(self):
        self.client.force_login(self.person)
        response = self.client.get(reverse("profile"))
        for control in ("avatar-current", "avatar-open", "avatar-dialog", "avatar-choose", "avatar-preview", "avatar-save", "avatar-cancel"):
            self.assertContains(response, f'id="{control}"')
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.person.status = User.Status.BLOCKED
        self.person.save(update_fields=["status"])
        response = self.client.get(reverse("profile"))
        self.assertNotContains(response, 'id="avatar-upload"')
        self.assertNotContains(response, 'id="avatar-choose"')

    def test_profile_status_is_shown_once(self):
        self.client.force_login(self.person)
        for language, expected in (("ru", "Активен"), ("en", "Active")):
            response = self.client.get(reverse("profile"), HTTP_ACCEPT_LANGUAGE=language)
            self.assertContains(response, f'<span class="state state-ready">{expected}</span>', count=1)
            self.assertNotContains(response, f"<p>{expected}</p>")

    def test_account_qr_number_and_editable_email_not_duplicated(self):
        self.person.is_staff = True
        self.person.save(update_fields=["is_staff"])
        self.client.force_login(self.person)
        response = self.client.get(reverse("account", args=[self.person.pk]), HTTP_ACCEPT_LANGUAGE="ru")
        self.assertContains(response, f"<strong>US {self.person.us}</strong>", count=1)
        self.assertNotContains(response, f"<h2>Доступ · US {self.person.us}</h2>")
        self.assertNotContains(response, f"<p>{self.person.email} ·")
        self.assertContains(response, f'value="{self.person.email}"')

    def test_other_employee_photo_is_read_only(self):
        from accounts.models import Avatar
        self.person.is_staff = True
        self.person.save(update_fields=["is_staff"])
        other = User.objects.create_user(username="other-avatar", email="other-avatar@example.test", status=User.Status.ACTIVE)
        Avatar.objects.create(user=other, image=b"test")
        self.client.force_login(self.person)
        response = self.client.get(reverse("account", args=[other.pk]))
        self.assertContains(response, 'id="avatar-open"')
        self.assertContains(response, 'id="avatar-dialog"')
        self.assertNotContains(response, 'id="avatar-upload"')
        self.assertNotContains(response, 'id="avatar-remove"')
