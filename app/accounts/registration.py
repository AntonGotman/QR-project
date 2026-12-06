from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .models import AccessProfile

TOKEN_SALT = "qrtrail.verify-email"
TOKEN_LIFETIME = timedelta(hours=24)


class InvalidVerificationLink(Exception):
    pass


@transaction.atomic
def register_employee(form):
    user = form.save()
    return AccessProfile.objects.create(
        user=user, email=form.cleaned_data["email"], display_name=form.cleaned_data["display_name"],
    )


def send_verification(profile):
    token = signing.dumps([profile.pk, profile.email, settings.PUBLIC_ORIGIN], salt=TOKEN_SALT)
    url = settings.PUBLIC_ORIGIN + reverse("verify_email", args=[token])
    send_mail(
        "QRTrail — подтверждение почты",
        f"Подтвердите почту для учётной записи «{profile.user.get_username()}». "
        f"Войдите под этим логином. Ссылка действует 24 часа.\n\n{url}\n",
        settings.DEFAULT_FROM_EMAIL,
        [profile.email],
    )


def read_verification_link(token):
    try:
        profile_id, email, origin = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_LIFETIME)
    except (signing.BadSignature, TypeError, ValueError) as error:
        raise InvalidVerificationLink from error
    if origin != settings.PUBLIC_ORIGIN or not isinstance(profile_id, int):
        raise InvalidVerificationLink
    return profile_id, email


@transaction.atomic
def verify_email(token, user_id):
    profile_id, email = read_verification_link(token)
    profile = AccessProfile.objects.select_for_update().filter(pk=profile_id, email=email).first()
    if profile is None:
        raise InvalidVerificationLink
    if profile.user_id != user_id:
        raise PermissionDenied
    if profile.email_verified_at is None:
        profile.email_verified_at = timezone.now()
        profile.save(update_fields=["email_verified_at"])
