from datetime import timedelta
from io import BytesIO
from unittest.mock import patch
from urllib.parse import urlsplit

from PIL import Image

from django.contrib.auth import get_user_model
from django.core import mail, signing
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .access import grant_employee_permissions
from .models import AccessProfile, AccountLink, Appeal
from .security import EMAIL_CHANGE, LINK_SALT, PASSWORD_RESET, send_account_message
from .testing import create_approved_profile


PASSWORD = "NorthWind-Original-426!"
NEW_PASSWORD = "LemonWorkshop-4096!"
OLD_EMAIL = "crew@example.test"
NEW_EMAIL = "updated@example.test"
PASSWORD_FORM = {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ProfileSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.employee = users.objects.create_user("crew", password=PASSWORD)
        cls.profile = create_approved_profile(cls.employee)
        grant_employee_permissions(cls.employee)
        cls.operator = users.objects.create_user("owner", password=PASSWORD)
        cls.admin_profile = create_approved_profile(cls.operator)
        cls.admin_profile.role = AccessProfile.Role.ADMINISTRATOR
        cls.admin_profile.save(update_fields=["role"])
        cls.other = users.objects.create_user("other", password=PASSWORD)
        create_approved_profile(cls.other)
        grant_employee_permissions(cls.other)

    def setUp(self):
        self.client.force_login(self.employee)
        self.admin = Client()
        self.admin.force_login(self.operator)
        self.other_browser = Client()
        self.other_browser.force_login(self.other)

    def mail_path(self, recipient, fragment):
        return next(
            urlsplit(line).path
            for message in reversed(mail.outbox) if message.to == [recipient]
            for line in message.body.splitlines() if fragment in line
        )

    def request_change(self, *, administrator=False, address=NEW_EMAIL):
        if administrator:
            response = self.admin.post(reverse("admin_email_change", args=[self.profile.pk]), {"email": address})
        else:
            response = self.client.post(reverse("request_email_change"), {"email": address})
        self.assertEqual(response.status_code, 302)
        return self.mail_path(address, "/profile/email/confirm/")

    def send_reset(self, recipient=OLD_EMAIL):
        url = reverse("send_password_reset", args=[self.profile.pk])
        self.assertEqual(self.admin.post(url).status_code, 302)
        return self.mail_path(recipient, "/password/reset/")

    def test_admin_request_notifies_old_mail_and_requires_owner_session_and_password(self):
        confirm = self.request_change(administrator=True)
        self.assertEqual([message.to for message in mail.outbox], [[OLD_EMAIL], [NEW_EMAIL]])
        self.assertIn(NEW_EMAIL, mail.outbox[0].body)
        self.assertNotIn("/profile/email/confirm/", mail.outbox[0].body)
        self.assertIn("«crew»", mail.outbox[1].body)
        self.assertEqual(Client().get(confirm).status_code, 302)
        self.assertEqual(self.admin.get(confirm).status_code, 403)
        self.assertEqual(self.other_browser.post(confirm, {"password": PASSWORD}).status_code, 403)
        self.assertContains(self.client.get(confirm), NEW_EMAIL)
        self.assertContains(self.client.post(confirm, {"password": "incorrect"}), "Введите текущий пароль")
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.email, OLD_EMAIL)

        original_approval = self.profile.approved_at
        self.assertRedirects(self.client.post(confirm, {"password": PASSWORD}), reverse("profile"))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.email, NEW_EMAIL)
        self.assertEqual(self.profile.approved_at, original_approval)
        self.assertEqual(self.client.post(confirm, {"password": PASSWORD}).status_code, 400)

    def test_reset_targets_confirmed_address_and_email_confirmation_cancels_old_links(self):
        confirm = self.request_change()
        reset = self.send_reset()
        self.assertEqual(mail.outbox[-1].to, [OLD_EMAIL])
        self.assertNotIn(NEW_EMAIL, mail.outbox[-1].body)
        self.assertEqual(self.client.get(reset).status_code, 302)
        self.assertRedirects(self.client.post(confirm, {"password": PASSWORD}), reverse("profile"))
        self.assertEqual(self.client.post(reverse("set_password"), PASSWORD_FORM).status_code, 400)
        self.assertEqual(Client().get(reset).status_code, 400)
        new_reset = self.send_reset(NEW_EMAIL)

        reset_client = Client()
        self.assertRedirects(reset_client.get(new_reset), reverse("set_password"))
        self.assertRedirects(reset_client.post(reverse("set_password"), PASSWORD_FORM), reverse("login"))
        self.assertEqual(reset_client.get(new_reset).status_code, 400)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.check_password(NEW_PASSWORD))

    def test_browser_cannot_send_reset_for_itself_or_for_someone_else(self):
        response = self.client.post(reverse("send_password_reset", args=[self.profile.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get(reverse("edit_user", args=[self.profile.pk])).status_code, 403)
        self.assertEqual(self.other_browser.get(reverse("profile_avatar", args=[self.profile.pk])).status_code, 403)
        self.assertEqual(self.other_browser.get(reverse("profile_label", args=[self.profile.pk])).status_code, 403)
        self.assertFalse(mail.outbox)

    def test_expired_and_superseded_account_links_are_refused(self):
        first = self.request_change()
        issued = AccountLink.objects.get(profile=self.profile, purpose=EMAIL_CHANGE)
        with patch("django.core.signing.time.time", return_value=1000):
            expired = signing.dumps(
                [self.profile.pk, str(issued.nonce), "https://irrelevant.example"],
                salt=f"{LINK_SALT}.{EMAIL_CHANGE}",
            )
        self.assertEqual(self.client.get(reverse("confirm_email_change", args=[expired])).status_code, 400)
        issued.requested_at = timezone.now() - timedelta(minutes=2)
        issued.save(update_fields=["requested_at"])
        second = self.request_change(address="second@example.test")
        self.assertEqual(self.client.get(first).status_code, 400)
        self.assertEqual(self.client.get(second).status_code, 200)

    def test_duplicate_confirmed_address_cannot_replace_current_address(self):
        confirm = self.request_change()
        AccessProfile.objects.filter(user=self.other).update(email=NEW_EMAIL)
        self.assertContains(
            self.client.post(confirm, {"password": PASSWORD}), "Этот адрес уже используется",
        )
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.email, OLD_EMAIL)

    def test_smtp_failure_leaves_current_address_and_allows_immediate_retry(self):
        with patch("accounts.security.get_connection", side_effect=OSError):
            response = self.client.post(reverse("request_email_change"), {"email": NEW_EMAIL})
        self.assertContains(response, "Не удалось отправить письмо на новый адрес")
        self.assertFalse(AccountLink.objects.filter(profile=self.profile).exists())
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.email, OLD_EMAIL)
        self.request_change()

    def test_old_mailbox_rejection_does_not_block_owners_email_change(self):
        def reject_old_address(subject, body, recipient):
            if recipient == OLD_EMAIL:
                raise OSError("old mailbox unavailable")
            return send_account_message(subject, body, recipient)

        with patch("accounts.security.send_account_message", side_effect=reject_old_address):
            response = self.client.post(reverse("request_email_change"), {"email": NEW_EMAIL}, follow=True)
        self.assertContains(response, "Уведомление на прежний адрес не отправлено")
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.email, OLD_EMAIL)
        confirm = self.mail_path(NEW_EMAIL, "/profile/email/confirm/")
        self.assertRedirects(self.client.post(confirm, {"password": PASSWORD}), reverse("profile"))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.email, NEW_EMAIL)

    def test_own_password_change_invalidates_pending_links_and_other_sessions(self):
        confirm = self.request_change()
        reset = self.send_reset()
        extra_session = Client()
        extra_session.force_login(self.employee)
        self.assertRedirects(self.client.post(
            reverse("edit_password"), {"old_password": PASSWORD, **PASSWORD_FORM},
        ), reverse("profile"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)
        self.assertEqual(extra_session.get(reverse("profile")).status_code, 302)
        self.assertEqual(self.client.get(confirm).status_code, 400)
        self.assertEqual(self.client.get(reset).status_code, 400)
        self.assertFalse(AccountLink.objects.filter(profile=self.profile, purpose=PASSWORD_RESET).exists())

    def test_user_status_filter_matches_badges_and_combines_with_role_and_query(self):
        url = reverse("users")
        for status, verified, approved, active in [
            ("unverified", False, False, True),
            ("pending", True, False, True),
            ("open", True, True, True),
            ("closed", True, True, False),
        ]:
            self.profile.email_verified_at = timezone.now() if verified else None
            self.profile.approved_at = timezone.now() if approved else None
            self.profile.approved_by = self.operator if approved else None
            self.profile.save()
            self.employee.is_active = active
            self.employee.save()
            for choice in ("unverified", "pending", "open", "closed"):
                response = self.admin.get(url, {"q": "rew", "role": "employee", "status": choice})
                self.assertEqual(("US " + self.profile.number) in response.content.decode(), choice == status)
            admins = self.admin.get(url, {"role": "administrator", "status": status})
            self.assertNotContains(admins, "US " + self.profile.number)

    def test_live_user_search_matches_profile_fields_and_combines_role(self):
        self.profile.display_name = "Анна Белова"
        self.profile.avatar = b""
        self.profile.email = "unique-address@example.test"
        self.profile.save()
        url = reverse("users")
        for query in ("бел", "REW", "Unique-Address", self.profile.number[2:5]):
            response = self.admin.get(url, {"q": query, "role": "employee"})
            self.assertContains(response, "US " + self.profile.number)
            self.assertContains(response, "АБ")
            self.assertNotContains(response, reverse("profile_avatar", args=[self.profile.pk]))
            self.assertNotContains(response, "US " + self.admin_profile.number)
        admins = self.admin.get(url, {"role": "administrator"})
        self.assertNotContains(admins, "US " + self.profile.number)
        self.assertContains(admins, "US " + self.admin_profile.number)
        self.assertEqual(self.client.get(url, {"q": "бел"}).status_code, 403)

    def test_profile_avatar_is_resized_and_administrator_can_change_login(self):
        photo = BytesIO()
        Image.new("RGB", (512, 280), "navy").save(photo, format="PNG")
        photo.seek(0)
        photo.name = "profile.png"
        self.assertRedirects(self.client.post(reverse("edit_profile"), {
            "display_name": "Имя сотрудника", "avatar_file": photo,
        }), reverse("profile"))
        result = self.client.get(reverse("profile_avatar", args=[self.profile.pk]))
        self.assertEqual(result["Content-Type"], "image/webp")
        self.assertEqual(Image.open(BytesIO(result.content)).size, (256, 256))
        self.assertEqual(self.admin.post(reverse("edit_user", args=[self.profile.pk]), {
            "display_name": "Имя сотрудника", "username": "crew-renamed",
        }).status_code, 302)
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.username, "crew-renamed")
        self.assertTrue(self.employee.check_password(PASSWORD))

    def test_appeal_is_private_and_only_admin_closes_it_once(self):
        response = self.client.post(reverse("create_appeal"), {
            "subject": "Этикетка", "message": "На предмете повреждена метка.",
        })
        appeal = Appeal.objects.get()
        self.assertEqual(appeal.author, self.employee)
        self.assertContains(self.client.get(response.url), "Этикетка")
        self.assertEqual(self.other_browser.get(response.url).status_code, 404)
        resolve = reverse("resolve_appeal", args=[appeal.pk])
        self.assertEqual(self.client.post(resolve).status_code, 403)
        self.admin.post(resolve)
        appeal.refresh_from_db()
        resolved_at = appeal.resolved_at
        self.assertEqual(appeal.resolved_by, self.operator)
        self.admin.post(resolve)
        appeal.refresh_from_db()
        self.assertEqual(appeal.resolved_at, resolved_at)
