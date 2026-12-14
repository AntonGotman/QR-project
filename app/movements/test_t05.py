from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Barrier
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit

from django.db import IntegrityError, close_old_connections, connection, connections
from django.test import Client, LiveServerTestCase
from django.urls import reverse

from catalog.labels import ITEM, PLACE, label_value
from catalog.models import Instance

from .commands import lock_instance
from .models import MovementEvent, MovementOperation
from .returns import RETURN_SCAN
from .tests import drill, employee


def post_http(address, path, payload, headers):
    with closing(HTTPConnection(*address, timeout=8)) as client:
        client.request("POST", path, body=payload, headers=headers)
        response = client.getresponse()
        return response.status, response.getheader("Location"), response.read()


class T05MovementTests(LiveServerTestCase):
    def setUp(self):
        self.first = employee("t05-employee-a")
        self.second = employee("t05-employee-b")
        self.drill = drill("00000001", "Стеллаж А")
        self.source = self.drill.place
        self.other_drill = drill("00000002", "Стеллаж Б")
        self.destination = self.other_drill.place
        self.card_url = reverse("instance_card", args=[self.drill.number])
        self.take_url = reverse("take_instance", args=[self.drill.number])

    def scan_to_take(self, actor):
        client = Client()
        client.force_login(actor)
        response = client.post(reverse("scanner"), {"code": label_value(ITEM, self.drill.number)})
        self.assertRedirects(response, self.card_url)
        key = client.get(self.card_url).context["take_key"]
        self.assertIsNotNone(key)
        return client, key

    def prepare_return(self):
        client, key = self.scan_to_take(self.first)
        self.assertRedirects(client.post(self.take_url, {"key": key}), self.card_url)
        start = client.post(reverse("start_return", args=[self.drill.number]))
        self.assertEqual(start.status_code, 302)
        for kind, number in ((PLACE, self.destination.number), (ITEM, self.drill.number)):
            response = client.post(start.url, {"code": label_value(kind, number)})
            self.assertRedirects(response, start.url)
        confirmation = client.get(start.url)
        self.assertContains(confirmation, "Подтвердить возврат")
        confirm_url = reverse("confirm_return", args=[self.drill.number, confirmation.context["key"]])
        return client, confirm_url

    def ledger(self):
        self.drill.refresh_from_db()
        return (
            (self.drill.position, self.drill.holder_id, self.drill.place_id, self.drill.position_version),
            list(MovementOperation.objects.order_by("pk").values()),
            list(MovementEvent.objects.order_by("pk").values()),
        )

    def test_concurrent_issue_at_row_lock_on_two_mysql_connections_has_one_holder_and_event(self):
        self.assert_concurrent_issue_has_one_holder_and_event()

    def test_concurrent_issue_of_new_unplaced_item_has_one_holder_and_event(self):
        Instance.objects.filter(pk=self.drill.pk).update(
            place=None, position=Instance.Position.AWAITING_PLACEMENT,
        )
        self.drill.refresh_from_db()
        self.assert_concurrent_issue_has_one_holder_and_event()

    def assert_concurrent_issue_has_one_holder_and_event(self):
        initial_position = self.drill.position
        source_id = self.drill.place_id
        candidates = [(actor, *self.scan_to_take(actor)) for actor in (self.first, self.second)]
        ready_to_lock = Barrier(2, timeout=8)
        mysql_connections = []

        def synchronize_at_row_lock(*args, **kwargs):
            self.assertFalse(connection.get_autocommit())
            with connection.cursor() as cursor:
                cursor.execute("SELECT CONNECTION_ID()")
                mysql_connections.append(cursor.fetchone()[0])
            ready_to_lock.wait()
            return lock_instance(*args, **kwargs)

        def confirm(candidate):
            actor, client, key = candidate
            close_old_connections()
            try:
                return actor, client.post(self.take_url, {"key": key})
            finally:
                connections.close_all()

        with patch("movements.take.lock_instance", side_effect=synchronize_at_row_lock):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(confirm, candidates))

        self.assertEqual(len(mysql_connections), 2)
        self.assertNotEqual(*mysql_connections)
        self.assertCountEqual([response.status_code for _, response in results], [302, 409])
        winner = next(actor for actor, response in results if response.status_code == 302)
        loser_response = next(response for _, response in results if response.status_code == 409)
        self.assertContains(loser_response, "Этот предмет уже выдан.", status_code=409)

        position, operations, events = self.ledger()
        self.assertEqual(position, (Instance.Position.WITH_HOLDER, winner.pk, None, 1))
        self.assertCountEqual([row["outcome"] for row in operations], ["taken", "already_held"])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["from_place_id"], source_id)
        self.assertEqual(MovementOperation.objects.get(pk=events[0]["operation_id"]).actor_id, winner.pk)
        print(
            f"T05 issue ({initial_position}): MySQL connections {mysql_connections}; HTTP 302/409; "
            f"holder {winner.username}; 1 issue event.",
        )

    def test_lost_return_response_replays_committed_result_and_rejects_changed_destination(self):
        client, confirm_url = self.prepare_return()
        before = self.ledger()
        server = urlsplit(self.live_server_url)
        upstream = (server.hostname, server.port)
        payload = urlencode({"place": self.destination.number}).encode()
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "X-CSRFToken": client.cookies["csrftoken"].value,
            "Cookie": "; ".join(f"{name}={cookie.value}" for name, cookie in client.cookies.items()),
        }
        discarded_responses = []

        class DropResponse(BaseHTTPRequestHandler):
            def do_POST(self):
                # Forward the request and read Django's response after commit. Close the client
                # connection without sending the status line or body.
                body = self.rfile.read(int(self.headers["Content-Length"]))
                discarded_responses.append(post_http(upstream, self.path, body, headers))

        with HTTPServer(("127.0.0.1", 0), DropResponse) as relay:
            relay.timeout = 8
            with ThreadPoolExecutor(max_workers=1) as pool:
                receive = pool.submit(relay.handle_request)
                with self.assertRaises(RemoteDisconnected):
                    post_http(relay.server_address, confirm_url, payload, headers)
                receive.result(timeout=10)

        self.assertEqual(len(discarded_responses), 1)
        self.assertEqual(discarded_responses[0][:2], (302, self.card_url))
        committed = self.ledger()
        self.assertEqual(committed[0], (Instance.Position.AT_PLACE, None, self.destination.pk, 2))
        self.assertEqual(len(committed[1]), len(before[1]) + 1)
        self.assertEqual(len(committed[2]), len(before[2]) + 1)
        self.assertEqual([row["action"] for row in committed[1]], ["take", "return"])
        self.assertEqual(committed[1][-1]["outcome"], "returned")
        self.assertEqual(committed[2][-1]["operation_id"], committed[1][-1]["id"])

        session = client.session
        session.pop(RETURN_SCAN)
        session.save()
        self.assertEqual(post_http(upstream, confirm_url, payload, headers), discarded_responses[0])
        changed = urlencode({"place": self.source.number}).encode()
        status, _, response_body = post_http(upstream, confirm_url, changed, headers)
        self.assertEqual(status, 409)
        self.assertIn("уже использован с другими параметрами", response_body.decode())
        self.assertEqual(self.ledger(), committed)
        print("T05 return: response discarded after commit; identical HTTP 302 on retry; changed place HTTP 409; 1 return event.")

    def test_mysql_event_insert_error_rolls_back_position_event_and_outcome(self):
        client, confirm_url = self.prepare_return()
        before = self.ledger()
        create_event = MovementEvent.objects.create

        def insert_duplicate_event(**fields):
            event = create_event(**fields)
            self.drill.refresh_from_db()
            self.assertEqual(self.drill.place_id, self.destination.pk)
            self.assertIsNone(self.drill.holder_id)
            self.assertEqual(self.drill.position_version, before[0][-1] + 1)
            self.assertEqual(event.operation.outcome, MovementOperation.Outcome.RETURNED)
            return create_event(**fields)

        with patch("movements.commands.MovementEvent.objects.create", side_effect=insert_duplicate_event):
            with self.assertRaises(IntegrityError) as error:
                client.post(confirm_url, {"place": self.destination.number})

        self.assertEqual(error.exception.args[0], 1062)
        self.assertIn("operation_id", str(error.exception))
        connection.close()
        self.assertEqual(self.ledger(), before)
        print("T05 rollback: MySQL 1062 on the second event insert; original holder, version, outcome rows and history preserved.")
