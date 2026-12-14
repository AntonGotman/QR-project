from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail, signing
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .access import TAKE_INSTANCE, VIEW_INSTANCE
from .models import AccessProfile
from .registration import TOKEN_SALT

REGISTRATION = {
    "username": "workshop-employee",
    "email": "Worker@example.test",
    "password1": "BenchRegister-0482!",
    "password2": "BenchRegister-0482!",
}


@override_settings(DEBUG=False, ALLOWED_HOSTS=["testserver"])
class ErrorPagesTests(SimpleTestCase):
    def test_invalid_host_shows_bad_request_before_authentication(self):
        response = self.client.get("/", HTTP_HOST="unconfigured.example")

        self.assertContains(response, "Некорректный запрос", status_code=400)
        self.assertContains(response, "interface/errors/400.webp", status_code=400)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class AccessTests(TestCase):
    def create_admin(self):
        with patch.dict("os.environ", {"QRTRAIL_FIRST_ADMIN_PASSWORD": "GraniteKeyboard-429!"}):
            call_command("bootstrap_admin", username="workshop-admin", email="admin@example.test", stdout=StringIO())
        return get_user_model().objects.get(username="workshop-admin")

    def register(self):
        response = self.client.post(reverse("register"), REGISTRATION)
        self.assertRedirects(response, reverse("access_status"))
        profile = AccessProfile.objects.get(user__username=REGISTRATION["username"])
        token_url = mail.outbox[-1].body.splitlines()[-1]
        link = token_url.split("/access/", 1)[1]
        return profile, f"/access/{link}"

    def test_employee_work_is_blocked_until_both_confirmations_and_then_scoped_to_role(self):
        admin = Client()
        admin.force_login(self.create_admin())
        profile, link = self.register()
        approve = reverse("approve_employee", args=[profile.pk])
        work = reverse("work")
        self.assertContains(self.client.get(reverse("access_status")), "Подтвердите электронную почту")
        self.assertEqual(self.client.get(work).status_code, 403)
        self.assertEqual(admin.post(approve).status_code, 409)
        self.assertEqual(self.client.get(link).status_code, 200)
        profile.refresh_from_db()
        self.assertIsNone(profile.email_verified_at)

        self.assertRedirects(self.client.post(link), reverse("email_verified"))
        self.assertContains(self.client.get(reverse("access_status")), "Ожидается одобрение администратора")
        self.assertEqual(self.client.get(work).status_code, 403)
        self.assertEqual(self.client.post(approve).status_code, 403)
        self.assertContains(admin.get(reverse("approval_queue")), "worker@example.test")
        self.assertRedirects(admin.post(approve), reverse("approval_queue"))

        self.assertContains(self.client.get(reverse("access_status")), "Доступ сотрудника открыт")
        self.assertContains(self.client.get(work), "Рабочая зона")
        self.assertEqual(self.client.get(reverse("approval_queue")).status_code, 403)
        self.assertEqual(admin.get(work).status_code, 403)
        profile.refresh_from_db()
        self.assertEqual(profile.approved_by.get_username(), "workshop-admin")
        self.assertTrue(profile.user.has_perms((VIEW_INSTANCE, TAKE_INSTANCE)))
        original_approval = profile.approved_at
        admin.post(approve)
        profile.refresh_from_db()
        self.assertEqual(profile.approved_at, original_approval)

    def test_registration_verification_requires_its_owner_to_sign_in(self):
        profile, link = self.register()
        other = Client()
        self.assertEqual(other.get(link).status_code, 302)
        other.force_login(self.create_admin())
        self.assertEqual(other.get(link).status_code, 403)
        self.assertEqual(other.post(link).status_code, 403)
        profile.refresh_from_db()
        self.assertIsNone(profile.email_verified_at)
        self.assertEqual(self.client.post(link).status_code, 302)

    def test_foreign_expired_and_modified_links_cannot_confirm_email(self):
        profile, link = self.register()
        foreign = signing.dumps(
            [profile.pk, profile.email, "https://other.example.test"], salt=TOKEN_SALT,
        )
        with patch("django.core.signing.time.time", return_value=1000):
            expired = signing.dumps(
                [profile.pk, profile.email, settings.PUBLIC_ORIGIN], salt=TOKEN_SALT,
            )
        modified = link.rstrip("/") + "x/"
        for path in (reverse("verify_email", args=[foreign]), reverse("verify_email", args=[expired]), modified):
            self.assertEqual(self.client.post(path).status_code, 400)
        profile.refresh_from_db()
        self.assertIsNone(profile.email_verified_at)

    def test_old_user_without_verified_profile_has_no_work_access(self):
        old = get_user_model().objects.create_user(username="legacy-worker")
        old.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="catalog", codename__in=["view_instance", "take_instance"],
        ))
        self.client.force_login(old)
        self.assertEqual(self.client.get(reverse("work")).status_code, 403)
        self.assertFalse(old.has_perm(VIEW_INSTANCE))
        self.assertFalse(old.has_perm(TAKE_INSTANCE))

    def test_normalized_email_cannot_register_twice(self):
        self.register()
        self.client.logout()
        response = self.client.post(reverse("register"), {
            **REGISTRATION, "username": "another-worker", "email": "worker@example.test",
        })
        self.assertContains(response, "Для этого адреса уже есть учётная запись.")
        self.assertEqual(AccessProfile.objects.count(), 1)

    def test_registration_survives_smtp_failure_and_can_resend(self):
        with patch("accounts.views.send_verification", side_effect=OSError("unavailable")):
            self.assertRedirects(self.client.post(reverse("register"), REGISTRATION), reverse("access_status"))
        self.assertContains(self.client.get(reverse("access_status")), "Письмо не отправлено.")
        self.assertRedirects(self.client.post(reverse("resend_email")), reverse("access_status"))
        self.assertEqual(mail.outbox[0].to, ["worker@example.test"])
        self.assertEqual(AccessProfile.objects.count(), 1)

    def test_first_admin_bootstrap_repeats_without_creating_or_replacing_an_account(self):
        first = self.create_admin()
        self.assertRegex(first.access_profile.number, r"^[0-9]{8}$")
        repeated = self.create_admin()
        self.assertEqual(repeated.pk, first.pk)
        self.assertEqual(repeated.access_profile.number, first.access_profile.number)
        with self.assertRaisesMessage(CommandError, "Первый администратор уже существует"):
            call_command("bootstrap_admin", username="other", email="other@example.test", stdout=StringIO())
        self.assertFalse(first.is_superuser)
        self.assertEqual(AccessProfile.objects.filter(first_admin=True).count(), 1)
