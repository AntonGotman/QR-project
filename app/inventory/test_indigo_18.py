from pathlib import Path
import re

from django.conf import settings
from django import forms
from django.core.exceptions import ValidationError
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils.translation import override

from accounts.models import User
from config.ui_language import ENGLISH, ui
from inventory.templatetags.ui_language import localize_form
from .models import Category, Item, Place, PlaceType, Transfer


class IndigoPresentationTests(SimpleTestCase):
    def test_static_template_translations(self):
        # All literal Cyrillic keys in tr/live_text must have an English entry.
        pattern = re.compile(r'{%\s*(?:tr|live_text)\s+"([^"]+)"')
        for path in (Path(settings.BASE_DIR) / "templates").rglob("*.html"):
            with self.subTest(template=path.name):
                missing = [key for key in pattern.findall(path.read_text(encoding="utf-8"))
                           if re.search(r"[А-Яа-яЁё]", key) and key not in ENGLISH]
                self.assertEqual(missing, [])

    def test_parameterized_form_error_is_translated_without_losing_code(self):
        form = forms.Form({"value": "ok"})
        form.fields["value"] = forms.CharField(
            label="Логин", widget=forms.TextInput(attrs={"placeholder": "Логин"})
        )
        self.assertTrue(form.is_valid())
        form.add_error("value", ValidationError(
            "Правила обновлены у %(count)s предметов.",
            params={"count": 3}, code="example",
        ))
        with override("en"):
            localize_form(form)
            self.assertEqual(list(form.errors["value"]), ["Rules updated for 3 items."])
            self.assertEqual(form.errors.as_data()["value"][0].code, "example")
            self.assertEqual(form.fields["value"].label, "Username")
            self.assertEqual(form.fields["value"].widget.attrs["placeholder"], "Username")
            # Rendering again must not interpolate parameters a second time.
            localize_form(form)
            self.assertEqual(list(form.errors["value"]), ["Rules updated for 3 items."])

    def test_dynamic_translation_preserves_identifiers_and_names(self):
        with override("en"):
            self.assertEqual(ui("В работе у US 00123456"), "In use by US 00123456")
            self.assertEqual(ui("Зарегистрирован в месте «Стол А»"), "Registered at “Стол А”")
        with override("ru"):
            self.assertEqual(ui("В работе у US 00123456"), "В работе у US 00123456")

    def test_semantic_account_and_transfer_statuses(self):
        with override("en"):
            for status, css in ((User.Status.ACTIVE, "state-ready"),
                                (User.Status.WAITING, "state-problem"),
                                (User.Status.BLOCKED, "state-blocked"),
                                (User.Status.DELETED, "state-neutral")):
                html = render_to_string("account_status_badge.html", {"person": User(status=status)})
                self.assertIn(f'class="state {css}"', html)
            for status, css in ((Transfer.State.WAITING, "state-problem"),
                                (Transfer.State.DONE, "state-ready"),
                                (Transfer.State.CANCELLED, "state-neutral")):
                html = render_to_string("inventory/transfer_status_badge.html", {"group": Transfer(state=status)})
                self.assertIn(f'class="state {css}"', html)


class IndigoWorkflowPresentationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = User.objects.create_user(username="p0-manager", email="p0-manager@example.test",
                                               status=User.Status.ACTIVE, is_staff=True)
        cls.worker = User.objects.create_user(username="p0-worker", email="p0-worker@example.test",
                                              status=User.Status.ACTIVE)
        kind = PlaceType.objects.create(name="Стеллаж")
        cls.place = Place.objects.create(name="Стеллаж № 2", kind=kind)
        cls.category = Category.objects.create(name="Инструменты")
        cls.item = Item.objects.create(name="Дрель Bosch", public_number=4287510042,
                                       category=cls.category, place=cls.place)

    def test_catalog_preserves_working_information(self):
        self.client.force_login(self.worker)
        page = self.client.get(reverse("workspace"), HTTP_ACCEPT_LANGUAGE="ru")
        for value in (self.item.name, self.place.name, self.category.name, "Доступен",
                      "ID 428751<strong>0042</strong>"):
            self.assertContains(page, value)
        self.assertContains(page, 'name="category"')
        self.assertContains(page, 'name="place"')
        self.assertContains(page, 'name="sort"')
        self.assertContains(page, 'name="state"')

    def test_history_filters_remain_open_and_permission_bound(self):
        url = reverse("item", args=[self.item.pk])
        self.client.force_login(self.manager)
        for choice in ("all", "incidents", "technical"):
            result = self.client.get(url, {"history": choice})
            self.assertContains(result, 'id="item-history" class="sheet detail-fold" open')
            self.assertContains(result, f'href="?history={choice}#item-history" aria-current="page"')
        self.client.force_login(self.worker)
        self.assertNotContains(self.client.get(url, {"history":"all"}), 'id="item-history"')

    def test_profile_status_remains_above_name_and_is_localized(self):
        self.client.force_login(self.manager)
        response = self.client.get(reverse("profile"), HTTP_ACCEPT_LANGUAGE="en")
        html = response.content.decode()
        identity = html.split('class="profile-name"', 1)[1].split("</div>", 1)[0]
        self.assertLess(identity.index("Active"), identity.index("<h2>"))
        self.assertContains(response, 'alt="Personal QR code US ')


    def test_p2_overview_archive_and_label_keep_navigation_and_identifiers(self):
        self.client.force_login(self.manager)
        overview = self.client.get(reverse("overview"), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(overview, 'class="sheet overview-group"', count=2)
        self.assertContains(overview, 'href="' + reverse("workspace") + '?state=available"')
        self.assertContains(overview, 'href="' + reverse("in_use") + '"')
        label = self.client.get(reverse("label_item", args=[self.item.pk]))
        self.assertContains(label, 'class="print-preview-stage"')
        self.assertContains(label, 'class="paper-label paper-label--item"')
        self.assertContains(label, 'ID 428751')
        self.assertContains(label, '<strong>0042</strong>')
        self.item.archived = True
        self.item.save(update_fields=["archived"])
        archive = self.client.get(reverse("archive"))
        self.assertContains(archive, str(self.item))
        self.assertContains(archive, 'class="row archive-row"')
        detail = self.client.get(reverse("item", args=[self.item.pk]))
        self.assertContains(detail, 'id="item-history"')
        self.assertContains(detail, reverse("problem_action", args=[self.item.pk, "restore"]))

    def test_p2_registration_guide_and_settings_in_english(self):
        self.client.logout()
        registration = self.client.get(reverse("register"), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(registration, 'class="auth-section-title"', count=3)
        self.assertContains(registration, "Personal information")
        self.assertContains(registration, "Sign-in details")
        self.assertContains(registration, "Security")
        self.client.force_login(self.manager)
        guide = self.client.get(reverse("ui_guide"), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(guide, '<details class="detail-fold" open>')
        self.assertContains(guide, 'class="guide-sections"')
        settings = self.client.get(reverse("ui_settings"), HTTP_ACCEPT_LANGUAGE="en")
        self.assertContains(settings, 'class="settings-version muted"')
        self.assertContains(settings, "Indigo 2.0")

    def test_workflow_detail_keeps_location_and_technical_status_separate(self):
        self.client.force_login(self.worker)
        detail = self.client.get(reverse("item", args=[self.item.pk]), HTTP_ACCEPT_LANGUAGE="ru")
        self.assertContains(detail, "custody-facts")
        self.assertContains(detail, "Техническое состояние")
        self.assertContains(detail, self.place.name)
        self.assertContains(detail, self.item.printed_number)
        place = self.client.get(reverse("place", args=[self.place.pk]), HTTP_ACCEPT_LANGUAGE="ru")
        self.assertContains(place, 'class="count-label">1</span>')
        self.assertContains(place, self.item.name)

    def test_workflow_employee_list_does_not_expose_avatar_to_workers(self):
        from accounts.models import Avatar
        Avatar.objects.create(user=self.worker, image=b"test")
        self.client.force_login(self.manager)
        page = self.client.get(reverse("people"), HTTP_ACCEPT_LANGUAGE="ru")
        self.assertContains(page, 'class="employee-list-avatar"')
        self.assertContains(page, reverse("avatar", args=[self.worker.pk]))
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(reverse("people")).status_code, 403)
        self.assertEqual(self.client.get(reverse("avatar", args=[self.manager.pk])).status_code, 403)

    def test_profile_copy_values_and_mobile_reading_order(self):
        self.client.force_login(self.manager)
        for language, role in (("ru", "Администратор"), ("en", "Administrator")):
            response = self.client.get(reverse("profile"), HTTP_ACCEPT_LANGUAGE=language)
            self.assertEqual(response.status_code, 200)
            html = response.content.decode()
            self.assertLess(html.index('class="sheet profile-facts"'), html.index('class="sheet label profile-qr"'))
            self.assertContains(response, 'class="profile-qr-frame"')
            self.assertContains(response, reverse("personal_qr"))
            for value in (self.manager.username, self.manager.email):
                self.assertContains(response, f'data-copy="{value}" data-copy-status="profile-copy-status"')
            self.assertContains(response, 'class="profile-field profile-role-field"')
            self.assertContains(response, f'<span class="profile-field-value">{role}</span>')
            self.assertNotContains(response, f'data-copy="{role}"')
            self.assertContains(response, f'data-copy="{self.manager.us}" data-copy-status="profile-us-status"')
            self.assertContains(response, f'US {self.manager.us}')

    def test_personal_label_preview_requires_login_and_uses_own_qr(self):
        url = reverse("personal_label")
        self.assertEqual(self.client.get(url).status_code, 302)
        for person in (self.worker, self.manager):
            self.client.force_login(person)
            profile = self.client.get(reverse("profile"))
            self.assertContains(profile, f'href="{url}"')
            self.assertContains(profile, 'class="profile-copy-value profile-field"')
            preview = self.client.get(url)
            self.assertContains(preview, reverse("personal_qr"))
            self.assertContains(preview, f"US {person.us}")
            self.assertContains(preview, 'id="print"')
            self.assertNotContains(preview, reverse("employee_qr", args=[person.pk]))
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(reverse("employee_label", args=[self.manager.pk])).status_code, 403)
