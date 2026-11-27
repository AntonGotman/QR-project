import json
import logging
from django.contrib.sessions.models import Session
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db.models import Max
from config.push import configuration, safe_endpoint
from inventory.models import Notice, PushSubscription

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Deliver generic notifications to opted-in active sessions. Run periodically; no private notice text is sent."

    def handle(self, *args, **kwargs):
        config = configuration()
        if not config:
            self.stdout.write("Web Push is not configured.")
            return
        import requests
        from pywebpush import WebPushException, webpush

        class NoRedirectSession(requests.Session):
            def post(self, url, **kwargs):
                if not safe_endpoint(url):
                    raise ValueError("Invalid push destination")
                return super().post(url, allow_redirects=False, **kwargs)

        sent = 0
        with NoRedirectSession() as client:
            for sub in PushSubscription.objects.select_related("user").iterator(chunk_size=100):
                session = Session.objects.filter(session_key=sub.session_key, expire_date__gt=timezone.now()).first()
                if (sub.user.status != "active" or not sub.user.is_active or not session
                        or str(session.get_decoded().get("_auth_user_id")) != str(sub.user_id)):
                    PushSubscription.objects.filter(pk=sub.pk, session_key=sub.session_key).delete()
                    continue
                latest = Notice.objects.filter(recipient_id=sub.user_id, acknowledged_at=None,
                                              pk__gt=sub.last_notice_id).aggregate(last=Max("pk"))["last"]
                if latest is None:
                    continue
                try:
                    result = webpush(subscription_info=sub.subscription, data=json.dumps({"lang": sub.language}),
                                     vapid_private_key=config["private"], vapid_claims={"sub": config["contact"]},
                                     ttl=120, timeout=5, requests_session=client)
                    if result.status_code not in (200, 201, 202, 204):
                        continue
                except WebPushException as exc:
                    if exc.response is not None and exc.response.status_code in (404, 410):
                        PushSubscription.objects.filter(pk=sub.pk, session_key=sub.session_key).delete()
                    continue
                except Exception:
                    log.warning("Web Push delivery failed for subscription %s", sub.pk)
                    continue
                PushSubscription.objects.filter(pk=sub.pk, session_key=sub.session_key,
                                               last_notice_id=sub.last_notice_id).update(last_notice_id=latest)
                sent += 1
        self.stdout.write(f"Push deliveries: {sent}")
