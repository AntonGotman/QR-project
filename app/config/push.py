import base64
import hashlib
import json
import os
import re
from urllib.parse import urlsplit

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Max
from django.http import JsonResponse
from django.utils.translation import get_language
from django.views.decorators.http import require_POST

from inventory.models import Notice, PushSubscription


def configuration():
    public, private, contact = (os.environ.get(key, "") for key in
                                ("QR_PUSH_PUBLIC_KEY", "QR_PUSH_PRIVATE_KEY", "QR_PUSH_CONTACT"))
    if not public or not private or not contact.startswith(("mailto:", "https://")):
        return None
    try:
        if len(decode_key(public)) != 65 or decode_key(public)[0] != 4:
            return None
    except ValueError:
        return None
    return {"public": public, "private": private, "contact": contact}


def decode_key(value):
    if not isinstance(value, str) or len(value) > 128 or not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", value):
        raise ValueError("key")
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def safe_endpoint(endpoint):
    if not isinstance(endpoint, str) or len(endpoint) > 2048 or any(c.isspace() for c in endpoint):
        return False
    try:
        url = urlsplit(endpoint)
        host = url.hostname or ""
        return (url.scheme == "https" and not url.username and not url.password and not url.fragment
                and url.port in (None, 443) and bool(url.path)
                and (host in ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com")
                     or host.endswith(".push.apple.com") or host.endswith(".notify.windows.com")))
    except ValueError:
        return False


def validated_subscription(data):
    if not isinstance(data, dict):
        raise ValueError("subscription")
    endpoint, keys = data.get("endpoint"), data.get("keys")
    if not safe_endpoint(endpoint) or not isinstance(keys, dict):
        raise ValueError("endpoint")
    public = decode_key(keys.get("p256dh"))
    if len(public) != 65 or public[0] != 4 or len(decode_key(keys.get("auth"))) != 16:
        raise ValueError("keys")
    return {"endpoint": endpoint, "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]}}


@login_required
@require_POST
@transaction.atomic
def subscription_view(request):
    if request.user.status != "active" or not request.session.session_key:
        return JsonResponse({"error": "forbidden"}, status=403)
    if len(request.body) > 8192:
        return JsonResponse({"error": "invalid"}, status=400)
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError("body")
        subscription = validated_subscription(data.get("subscription"))
    except (ValueError, TypeError, UnicodeError):
        return JsonResponse({"error": "invalid"}, status=400)
    digest = hashlib.sha256(subscription["endpoint"].encode()).hexdigest()
    own = PushSubscription.objects.filter(endpoint_hash=digest, user=request.user, session_key=request.session.session_key)
    action = data.get("action")
    if action == "status":
        return JsonResponse({"enabled": own.exists()})
    if action == "disable":
        own.delete()
        return JsonResponse({"enabled": False})
    if action != "enable" or not configuration():
        return JsonResponse({"error": "unavailable"}, status=400)
    from accounts.models import User
    actor = User.objects.select_for_update().get(pk=request.user.pk)
    if actor.status != User.Status.ACTIVE:
        return JsonResponse({"error": "forbidden"}, status=403)
    if not PushSubscription.objects.filter(endpoint_hash=digest, user=actor).exists() and PushSubscription.objects.filter(user=actor).count() >= 10:
        return JsonResponse({"error": "limit"}, status=400)
    last = Notice.objects.filter(recipient=actor).aggregate(last=Max("pk"))["last"] or 0
    PushSubscription.objects.update_or_create(endpoint_hash=digest, defaults={
        "user": request.user, "session_key": request.session.session_key, "subscription": subscription,
        "language": "en" if (get_language() or "").startswith("en") else "ru", "last_notice_id": last,
    })
    return JsonResponse({"enabled": True})
