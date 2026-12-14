from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, local
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from accounts.access import grant_employee_permissions
from accounts.models import AccessProfile
from accounts.testing import create_approved_profile
from catalog.labels import ITEM, PLACE, InvalidLabel, label_value, read_label
from catalog.models import Instance, Place
from catalog.test_editing import administrator
from movements.returns import RETURN_SCAN
from movements.scan import TAKE_SCAN

from .models import Reservation


class PublicNumbersTests(TestCase):
    def setUp(self):
        self.admin = administrator("owner")
        self.client.force_login(self.admin)

    def test_collisions_cross_types_and_retired_numbers_stay_reserved(self):
        with patch("identifiers.models.secrets.randbelow", side_effect=[234, 234, 234, 1723456789, 234, 77]):
            place = Place.objects.create(name="А")
            item = Instance.objects.create(name="Ключ", place=place)
            self.assertEqual((place.number, item.number), ("0000000234", "1723456789"))
            results = self.client.get(reverse("catalog"), {"q": "234"}).context
            self.assertIn(place, results["places"])
            self.assertIn(item, results["instances"])
            item.delete()
            place.delete()
            self.assertEqual(Place.objects.create(name="Б").number, "0000000077")

    def test_same_type_collisions_retry_and_keep_leading_zeroes(self):
        with patch("identifiers.models.secrets.randbelow", side_effect=[1, 1, 2, 3, 3, 4]):
            first = Place.objects.create(name="А")
            second = Place.objects.create(name="Б")
            a = Instance.objects.create(name="Ключ", place=first)
            b = Instance.objects.create(name="Ключ", place=second)
        self.assertEqual([first.number, second.number, a.number, b.number],
                         ["0000000001", "0000000002", "0000000003", "0000000004"])

    def test_generation_exhausted_leaves_no_partial_card(self):
        with patch("identifiers.models.secrets.randbelow", return_value=23):
            Place.objects.create(name="Занято")
            response = self.client.post(reverse("create_instance"), {"name": "Дрель"})
        self.assertContains(response, "Не удалось присвоить")
        self.assertFalse(Instance.objects.exists())

    def test_no_number_field_or_http_override_on_create_or_edit(self):
        for kind, model in (("place", Place), ("instance", Instance)):
            url = reverse("create_" + kind)
            self.assertNotContains(self.client.get(url), 'name="number"')
            data = {"name": "Новое", "number": "1111111111"}
            self.assertEqual(self.client.post(url, data).status_code, 200)
            self.assertFalse(model.objects.exists())
            self.client.post(url, {"name": "Новое"})
            record = model.objects.get()
            number = record.number
            self.assertRegex(number, r"^[0-9]{10}$")
            edit = reverse("edit_" + kind, args=[number])
            self.client.post(edit, {**data, "version": 0})
            self.client.post(edit, {"name": "Правка", "version": 0})
            record.refresh_from_db()
            self.assertEqual((record.name, record.number), ("Правка", number))
            record.number = "9999999999" if number != "9999999999" else "8888888888"
            with self.assertRaises(ValidationError):
                record.save()

    def test_profile_number_collision_search_and_edit(self):
        taken = int(self.admin.access_profile.number)
        candidate = 42 if taken != 42 else 43
        worker = get_user_model().objects.create_user(username="staff")
        with patch("identifiers.models.secrets.randbelow", side_effect=[taken, candidate]):
            profile = create_approved_profile(worker)
        self.assertEqual(profile.number, f"{candidate:08d}")
        url = reverse("users")
        for query in (profile.number, "US " + profile.number, "US-" + profile.number, profile.number[-4:]):
            self.assertContains(self.client.get(url, {"q": query}), "US " + profile.number)
        self.assertNotContains(self.client.get(url, {"q": "US invalid"}), "US " + profile.number)
        self.client.force_login(worker)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.post(reverse("edit_profile"), {"display_name": "Тест", "number": "12345678"})
        profile.refresh_from_db()
        self.assertEqual((profile.display_name, profile.number), ("Тест", f"{candidate:08d}"))

    def test_registration_ignores_injected_us_and_rolls_back_if_no_free_number(self):
        guest = Client()
        data = {
            "username": "new-user", "email": "new@example.test", "number": "12345678",
            "password1": "ForTesting.2837", "password2": "ForTesting.2837",
        }
        taken = int(self.admin.access_profile.number)
        with patch("identifiers.models.secrets.randbelow", return_value=taken):
            self.assertContains(guest.post(reverse("register"), data), "Не удалось присвоить")
        self.assertFalse(get_user_model().objects.filter(username="new-user").exists())
        available = 0 if taken else 1
        with patch("identifiers.models.secrets.randbelow", return_value=available):
            self.assertEqual(guest.post(reverse("register"), data).status_code, 302)
        self.assertEqual(AccessProfile.objects.get(email=data["email"]).number, f"{available:08d}")

    def test_both_lengths_roundtrip_and_foreign_or_invalid_numbers_fail(self):
        for kind in (ITEM, PLACE):
            for number in ("00000001", "0000000001"):
                self.assertEqual(read_label(label_value(kind, number)).number, number)
                with self.assertRaises(InvalidLabel):
                    read_label(label_value(kind, number, origin="https://foreign.invalid"))
            for invalid in ("1234567", "123456789", "12345678901", "１２３４５６７８９０"):
                with self.assertRaises(InvalidLabel):
                    read_label(label_value(kind, invalid))

    def test_new_labels_reprint_and_scan_for_issue_and_return(self):
        worker = get_user_model().objects.create_user(username="worker")
        create_approved_profile(worker)
        grant_employee_permissions(worker)
        employee = Client()
        employee.force_login(worker)
        place = Place.objects.create(name="Полка")
        item = Instance.objects.create(name="Дрель", place=place)
        for kind, record in ((ITEM, item), (PLACE, place)):
            svg = reverse("label_svg", args=[kind, record.number])
            first = self.client.get(svg)
            self.assertContains(first, "ID " + record.number[:-4])
            self.assertContains(first, ">" + record.number[-4:] + "</text>")
            self.assertEqual(first.content, self.client.get(svg).content)
        code = {"code": label_value(ITEM, item.number)}
        employee.post(reverse("scanner"), code)
        key = employee.session[TAKE_SCAN]["key"]
        issued = employee.post(reverse("take_instance", args=[item.number]), {"key": key})
        self.assertEqual(issued.status_code, 302)
        scan = employee.post(reverse("start_return", args=[item.number])).url
        employee.post(scan, {"code": label_value(PLACE, place.number)})
        employee.post(scan, code)
        confirm = reverse("confirm_return", args=[item.number, employee.session[RETURN_SCAN]["key"]])
        self.assertEqual(employee.post(confirm, {"place": place.number}).status_code, 302)
        item.refresh_from_db()
        self.assertEqual(item.place, place)
        self.assertIsNone(item.holder)


class ConcurrentReservationTests(TransactionTestCase):
    def test_two_admins_submit_place_and_item_with_same_candidate(self):
        clients = [Client(), Client()]
        for index, client in enumerate(clients):
            client.force_login(administrator(f"admin-{index}"))
        start = Barrier(2, timeout=10)
        worker = local()

        def candidate(limit):
            if getattr(worker, "attempted", False):
                return 43
            worker.attempted = True
            start.wait()
            return 42

        def create(client, route):
            try:
                return client.post(reverse(route), {"name": "Объект"}).status_code
            finally:
                connections.close_all()

        with patch("identifiers.models.secrets.randbelow", candidate), ThreadPoolExecutor(2) as pool:
            statuses = list(pool.map(create, clients, ["create_place", "create_instance"]))
        self.assertEqual(statuses, [302, 302])
        self.assertEqual({Place.objects.get().number, Instance.objects.get().number}, {"0000000042", "0000000043"})
        self.assertEqual(Reservation.objects.filter(number__in=["0000000042", "0000000043"]).count(), 2)
