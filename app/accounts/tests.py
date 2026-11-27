import re
from datetime import date, timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .forms import ProfileForm
from .models import AuditEvent, Registration

User = get_user_model()


class AccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser(
            "admin",
            "admin@example.test",
            "Control-admin-913",
            full_name="Администратор",
            status=User.Status.ACTIVE,
        )
        cls.staff = User.objects.create_user(
            "manager",
            "manager@example.test",
            "Control-staff-913",
            is_staff=True,
            status=User.Status.ACTIVE,
        )
        cls.data = {
            "username": " ALICE ",
            "password": "Telescope-821-Blue",
            "password_confirmation": "Telescope-821-Blue",
            "email": "Alice@Example.Test",
            "full_name": "Анна Мирова",
            "birth_date": "2000-02-18",
            "position": "",
        }

    def test_employee_numbers_preserve_leading_zero_and_resolve_old_qr(self):
        from inventory.labels import label_url, parse_label

        with patch("accounts.models.secrets.randbelow", side_effect=[int(self.staff.us), 42]):
            employee = User.objects.create(username="employee", email="us@example.test")
        self.assertEqual(employee.us, "00000042")
        for kind, key in (("us", employee.pk), ("employee", employee.us)):
            self.assertEqual(parse_label(label_url(kind, key)), ("us", employee.pk))

    def test_deleted_profile_is_read_only_and_private(self):
        person = self.enroll()
        page = reverse("account", args=[person.pk])
        manager = self.manager()
        root = Client()
        root.force_login(self.root)
        payload = {"action": "delete", "confirm_us": person.us}
        self.assertEqual(manager.post(page, payload).status_code, 403)
        self.assertEqual(root.post(page, {"action": "delete"}).status_code, 400)
        self.assertRedirects(root.post(page, payload), page)
        self.assertContains(root.get(page), person.email)
        self.assertEqual(root.post(page, {"action": "activate"}).status_code, 403)
        self.assertRedirects(self.client.get(reverse("profile")), "/login/?next=/")
        self.assertNotContains(manager.get(page), person.email)
        self.assertNotContains(manager.get(reverse("people")), person.full_name)
        viewer = User.objects.create_user(username="viewer", email="viewer@example.test",
                                          status=User.Status.ACTIVE)
        self.client.force_login(viewer)
        result = self.client.get(reverse("employee_status", args=[person.us]))
        self.assertContains(result, "Профиль удалён")
        self.assertContains(result, person.us)
        self.assertNotContains(result, person.full_name)
        self.assertEqual(manager.get(reverse("employee_label", args=[person.pk])).status_code, 403)
        self.assertEqual(manager.get(reverse("avatar", args=[person.pk])).status_code, 404)

    def test_registration_requires_matching_passwords(self):
        for confirmation in ("", "different"):
            response = self.client.post(reverse("register"), {**self.data, "password_confirmation": confirmation})
            self.assertIn("password_confirmation", response.context["form"].errors)
        self.assertFalse(Registration.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

    def test_profile_field_boundaries(self):
        for field, good, bad in (
            ("username", (" abcd ",), (" abc ",)),
            ("full_name", ("Пётр Орлов", "John Smith", "Анна-Мария", "O’Neil"), ("Иван2", "123", " ")),
            ("birth_date", (date(1900, 1, 1), timezone.localdate()),
             (date(1899, 12, 31), timezone.localdate() + timedelta(days=1))),
        ):
            for value in good:
                with self.subTest(field=field, value=value):
                    self.assertTrue(ProfileForm({**self.data, field: value}).is_valid())
            for value in bad:
                with self.subTest(field=field, value=value):
                    self.assertIn(field, ProfileForm({**self.data, field: value}).errors)

    def test_existing_short_login_allows_sign_in_and_position_edit(self):
        employee = User.objects.create_user(
            username="xy", password=self.data["password"], email="old@example.test",
            full_name="Анна", birth_date=date(2000, 1, 1),
        )
        self.assertRedirects(self.client.post(reverse("login"), {
            "username": "xy", "password": self.data["password"],
        }), reverse("profile"))
        panel = reverse("account", args=[employee.pk])
        self.manager().post(panel, {
            **self.data, "username": "xy", "email": employee.email,
            "position": "Мастер", "action": "edit",
        })
        employee.refresh_from_db()
        self.assertEqual((employee.username, employee.position), ("xy", "Мастер"))

    def apply(self):
        response = self.client.post(reverse("register"), self.data)
        self.assertRedirects(response, reverse("verify"))
        return self.latest_code()

    def latest_code(self):
        return re.search(r"\d{6}", mail.outbox[-1].body).group()

    def enroll(self):
        self.client.post(reverse("verify"), {"code": self.apply()})
        return User.objects.get(username="alice")

    def manager(self):
        client = Client()
        client.force_login(self.staff)
        return client

    def test_blocked_owner_cannot_remove_avatar(self):
        from .models import Avatar

        person = self.enroll()
        Avatar.objects.create(user=person, image=b"existing photo")
        self.manager().post(reverse("account", args=[person.pk]), {
            "action": "block", "reason": "Проверка доступа",
        })
        response = self.client.post(reverse("profile"), {"action": "remove_avatar"})
        self.assertContains(response, "Проверка доступа", status_code=403)
        self.assertTrue(Avatar.objects.filter(user=person).exists())

    def test_k01_repeat_code_normalized_identity_and_duplicate_post(self):
        original = self.apply()
        self.assertFalse(User.objects.filter(username="alice").exists())
        self.client.post(reverse("verify"), {"action": "resend"})
        self.assertEqual(len(mail.outbox), 1)
        Registration.objects.update(sent_at=timezone.now() - timedelta(seconds=61))
        self.client.post(reverse("verify"), {"action": "resend"})
        replacement = self.latest_code()
        self.assertNotEqual(original, replacement)
        self.assertContains(
            self.client.post(reverse("verify"), {"code": original}), "Код не подошёл"
        )
        self.assertRedirects(
            self.client.post(reverse("verify"), {"code": replacement}),
            reverse("profile"),
        )
        self.client.post(reverse("verify"), {"code": replacement})
        user = User.objects.get(username="alice")
        self.assertEqual(user.status, User.Status.WAITING)
        self.assertEqual(user.email, "alice@example.test")
        self.assertTrue(user.check_password(self.data["password"]))
        guest = Client()
        for field, value in [
            ("email", "different@example.test"),
            ("username", "different"),
        ]:
            self.assertContains(
                guest.post(reverse("register"), {**self.data, field: value}),
                "Логин недоступен" if field == "email" else "Адрес электронной почты занят",
            )
        self.assertEqual(Registration.objects.count(), 0)

    def test_k01_expiration_and_attempt_limit(self):
        code = self.apply()
        wrong = "111111" if code != "111111" else "222222"
        for _ in range(5):
            self.client.post(reverse("verify"), {"code": wrong})
        self.assertContains(
            self.client.post(reverse("verify"), {"code": code}), "Запросите новый код"
        )
        Registration.objects.update(
            attempts=0, sent_at=timezone.now() - timedelta(minutes=11)
        )
        self.assertContains(
            self.client.post(reverse("verify"), {"code": code}), "Запросите новый код"
        )
        self.assertFalse(User.objects.filter(username="alice").exists())

    def test_mail_failure_can_retry(self):
        with patch("accounts.services.deliver", return_value=False):
            self.client.post(reverse("register"), self.data)
        self.assertIsNone(Registration.objects.get().sent_at)
        self.client.post(reverse("verify"), {"action": "resend"})
        self.assertEqual(len(mail.outbox), 1)

    def test_k02_activation_from_list_and_scanner(self):
        user = self.enroll()
        panel = reverse("account", args=[user.pk])
        manager = self.manager()
        self.assertContains(
            manager.get(reverse("people"), {"status": "waiting"}), panel
        )
        self.assertRedirects(
            manager.post(
                reverse("scanner"),
                {
                    "code": settings.PUBLIC_ORIGIN
                    + reverse("external_us", args=[user.pk])
                },
            ),
            panel,
        )
        self.assertContains(self.client.get(reverse("personal_qr")), "<svg")
        self.assertNotContains(
            self.client.get(reverse("scanner")), "<video", status_code=403
        )
        self.assertEqual(self.client.get(reverse("workspace")).status_code, 403)
        self.assertEqual(
            self.client.post(panel, {"action": "activate"}).status_code, 403
        )
        manager.post(panel, {"action": "activate"})
        self.assertNotContains(
            manager.get(reverse("people"), {"status": "waiting"}), panel
        )
        self.assertEqual(self.client.get(reverse("workspace")).status_code, 200)

    def test_k03_block_open_session_and_protect_root(self):
        user = self.enroll()
        panel = reverse("account", args=[user.pk])
        manager = self.manager()
        manager.post(panel, {"action": "activate"})
        manager.post(panel, {"action": "promote"})
        self.assertEqual(self.client.get(reverse("people")).status_code, 200)
        manager.post(panel, {"action": "block", "reason": "Проверка профиля"})
        self.assertContains(self.client.get(reverse("profile")), "Проверка профиля")
        for route in ["people", "workspace", "scanner"]:
            self.assertEqual(self.client.get(reverse(route)).status_code, 403)
        for action in ("block", "edit", "demote", "reset", "deactivate"):
            self.assertEqual(
                manager.post(
                    reverse("account", args=[self.root.pk]), {"action": action}
                ).status_code,
                403,
            )
        self.assertEqual(
            AuditEvent.objects.filter(action="protected_denied").count(), 5
        )
        manager.post(panel, {"action": "activate"})
        manager.post(panel, {"action": "demote"})
        self.assertEqual(self.client.get(reverse("people")).status_code, 403)
        self.assertEqual(self.client.get(reverse("workspace")).status_code, 200)

    def test_reset_expires_is_single_use_and_invalidates_session(self):
        user = self.enroll()
        panel = reverse("account", args=[user.pk])
        manager = self.manager()
        manager.post(panel, {"action": "reset"})
        token = mail.outbox[-1].body.split("#")[1].split()[0]
        payload = {
            "token": token,
            "new_password1": "Updated-Magnet-985",
            "new_password2": "Updated-Magnet-985",
        }
        endpoint = reverse("link", args=["reset"])
        guest = Client()
        check = {"token": token, "action": "check"}
        self.assertNotContains(guest.get(endpoint), 'name="new_password1"')
        self.assertContains(guest.post(endpoint, check), 'name="new_password1"')
        with self.settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assertNotContains(guest.post(endpoint, check), 'name="new_password1"', status_code=400)
            self.assertEqual(guest.post(endpoint, payload).status_code, 400)
        self.assertRedirects(guest.post(endpoint, payload), reverse("login"))
        self.assertNotContains(guest.post(endpoint, check), 'name="new_password1"', status_code=400)
        self.assertEqual(guest.post(endpoint, payload).status_code, 400)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)
        self.assertTrue(
            guest.login(username="alice", password=payload["new_password1"])
        )

    def test_email_change_requires_confirmation_and_revokes_old_link(self):
        user = self.enroll()
        panel = reverse("account", args=[user.pk])
        manager = self.manager()
        for address in ("first@example.test", "new@example.test"):
            manager.post(panel, {**self.data, "email": address, "action": "edit"})
        user.refresh_from_db()
        self.assertEqual(user.email, "alice@example.test")
        endpoint = reverse("link", args=["email"])
        tokens = [m.body.split("#")[1].split()[0] for m in mail.outbox[-2:]]
        guest = Client()
        self.assertEqual(guest.post(endpoint, {"token": tokens[0]}).status_code, 400)
        self.assertEqual(guest.post(endpoint, {"token": tokens[1], "action": "check"}).status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.email, "alice@example.test")
        self.assertEqual(guest.post(endpoint, {"token": tokens[1]}).status_code, 302)
        user.refresh_from_db()
        self.assertEqual(user.email, "new@example.test")

    def test_bootstrap_preserves_existing_login_and_password(self):
        previous = self.root.password
        call_command("bootstrap_admin")
        self.root.refresh_from_db()
        self.assertEqual(self.root.password, previous)
        self.assertEqual(User.objects.filter(username="admin").count(), 1)
