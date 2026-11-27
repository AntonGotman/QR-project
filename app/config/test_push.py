import base64
import json
from unittest.mock import patch
from django.test import TestCase
from django.urls import reverse
from accounts.models import User
from inventory.models import PushSubscription
from config.push import safe_endpoint


class PushTests(TestCase):
    def test_endpoint_allowlist(self):
        self.assertTrue(safe_endpoint("https://fcm.googleapis.com/fcm/send/example"))
        for url in ("http://fcm.googleapis.com/x", "https://localhost/x", "https://fcm.googleapis.com.evil.example/x", "https://fcm.googleapis.com@localhost/x", "https://fcm.googleapis.com:81/x"):
            self.assertFalse(safe_endpoint(url))

    @patch("config.push.configuration", return_value={"public":"test","private":"test","contact":"mailto:test@example.test"})
    def test_subscription_enable_disable(self, config):
        user = User.objects.create_user(username="push-test", email="push-test@example.test", status=User.Status.ACTIVE)
        self.client.force_login(user)
        enc = lambda v: base64.urlsafe_b64encode(v).decode().rstrip("=")
        subscription = {"endpoint":"https://fcm.googleapis.com/fcm/send/test","keys":{"p256dh":enc(b"\x04"+b"x"*64),"auth":enc(b"x"*16)}}
        url = reverse("ui_push")
        def post(action):
            return self.client.post(url, json.dumps({"action":action,"subscription":subscription}), content_type="application/json")
        self.assertEqual(post("enable").json(), {"enabled":True})
        self.assertEqual(PushSubscription.objects.filter(user=user).count(), 1)
        self.assertEqual(post("status").json(), {"enabled":True})
        self.assertEqual(post("disable").json(), {"enabled":False})
        self.assertFalse(PushSubscription.objects.filter(user=user).exists())
