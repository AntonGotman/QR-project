from datetime import timedelta
from secrets import randbelow
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import RateLimit, Registration

CODE_TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5


def digest(purpose, value):
    return salted_hmac(purpose, str(value), algorithm="sha256").hexdigest()


@transaction.atomic
def allow_attempt(purpose, identifier, maximum, seconds):
    now = timezone.now()
    row, _ = RateLimit.objects.select_for_update().get_or_create(
        key=digest(purpose, identifier), defaults={"starts_at": now}
    )
    if row.starts_at + timedelta(seconds=seconds) <= now:
        row.starts_at, row.hits = now, 0
    if row.hits >= maximum:
        return False
    row.hits += 1
    row.save(update_fields=["starts_at", "hits"])
    return True


def deliver(email, subject, body):
    try:
        return bool(send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [email]))
    except (SMTPException, OSError):
        return False


@transaction.atomic
def send_code(pk, ip):
    registration = Registration.objects.select_for_update().filter(pk=pk).first()
    if registration is None:
        return "Заявка завершена. Войдите в профиль."
    now = timezone.now()
    if registration.sent_at and registration.sent_at + timedelta(seconds=60) > now:
        return "Новый код можно запросить через минуту после отправки."
    if not allow_attempt("mail-ip", ip, 30, 3600) or not allow_attempt(
        "mail-address", registration.email, 5, 3600
    ):
        return "Достигнут лимит писем. Повторите попытку через час."
    code = f"{randbelow(1000000):06d}"
    while digest(str(pk), code) == registration.code_digest:
        code = f"{randbelow(1000000):06d}"
    if not deliver(
        registration.email,
        "Подтверждение регистрации",
        f"Ваш код: {code}\nКод действует 10 минут.",
    ):
        return "Почта временно недоступна. Нажмите «Отправить код повторно»."
    registration.code_digest = digest(str(pk), code)
    registration.sent_at = now
    registration.attempts = 0
    registration.save(update_fields=["code_digest", "sent_at", "attempts"])
    return ""
