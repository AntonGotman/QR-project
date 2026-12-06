from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.mail import EmailMessage, get_connection
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from .access import approved_for
from .models import AccessProfile, AccountLink


EMAIL_CHANGE = AccountLink.Purpose.EMAIL_CHANGE
PASSWORD_RESET = AccountLink.Purpose.PASSWORD_RESET
LINK_SALT = "qrtrail.account-link"
LINK_EXPIRY = {EMAIL_CHANGE: timedelta(hours=24), PASSWORD_RESET: timedelta(hours=1)}
SEND_COOLDOWN = timedelta(minutes=1)


class InvalidAccountLink(Exception):
    pass


class AccountConflict(Exception):
    pass


def locked_account(profile_id, *, require_verified=True):
    user_id = AccessProfile.objects.values_list("user_id", flat=True).get(pk=profile_id)
    user = get_user_model().objects.select_for_update().get(pk=user_id)
    profile = AccessProfile.objects.select_for_update().get(pk=profile_id)
    if require_verified and (not user.is_active or profile.email_verified_at is None or not user.has_usable_password()):
        raise PermissionDenied
    return user, profile


def may_manage_account(actor, owner, *, administrator_only=False):
    if not administrator_only and actor.pk == owner.pk:
        return
    if not approved_for(actor, AccessProfile.Role.ADMINISTRATOR):
        raise PermissionDenied


@transaction.atomic
def issue_link(actor, profile_id, purpose, new_email=""):
    owner, profile = locked_account(profile_id)
    may_manage_account(actor, owner, administrator_only=(purpose == PASSWORD_RESET))
    if purpose == EMAIL_CHANGE:
        if new_email == profile.email or AccessProfile.objects.filter(email=new_email).exists():
            raise AccountConflict("Укажите другой свободный адрес электронной почты.")
    previous = AccountLink.objects.filter(profile=profile, purpose=purpose).first()
    now = timezone.now()
    if previous and now - previous.requested_at < SEND_COOLDOWN:
        raise AccountConflict("Подождите минуту перед повторной отправкой.")
    link, _ = AccountLink.objects.update_or_create(
        profile=profile, purpose=purpose,
        defaults={"nonce": uuid4(), "new_email": new_email, "requested_at": now},
    )
    token = signing.dumps([profile.pk, str(link.nonce), settings.PUBLIC_ORIGIN], salt=f"{LINK_SALT}.{purpose}")
    return link, token, owner.get_username(), profile.email


def send_account_message(subject, body, recipient):
    letter = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient])
    if get_connection().send_messages([letter]) != 1:
        raise OSError("SMTP did not accept the account message.")


def notify_previous_address(username, confirmed_email, new_email):
    try:
        send_account_message(
            "QRTrail — запрошена смена почты",
            f"Для учётной записи «{username}» запрошена смена почты на {new_email}. "
            "Текущий адрес действует до подтверждения нового. Если вы не ожидали изменения, обратитесь к администратору.",
            confirmed_email,
        )
    except OSError:
        return False
    return True


def deliver_link(actor, profile_id, purpose, new_email=""):
    link, token, username, confirmed_email = issue_link(actor, profile_id, purpose, new_email)
    notified = True
    try:
        if purpose == EMAIL_CHANGE:
            # The old mailbox may no longer exist. Its notice must not block the owner's confirmation.
            notified = notify_previous_address(username, confirmed_email, new_email)
            url = settings.PUBLIC_ORIGIN + reverse("confirm_email_change", args=[token])
            send_account_message(
                "QRTrail — подтвердите новую почту",
                f"Войдите в учётную запись «{username}» и подтвердите смену почты её текущим паролем. "
                f"Ссылка действует 24 часа.\n\n{url}\n",
                new_email,
            )
        else:
            url = settings.PUBLIC_ORIGIN + reverse("open_password_reset", args=[token])
            send_account_message(
                "QRTrail — восстановление пароля",
                f"Для учётной записи «{username}» запрошено восстановление пароля. "
                f"Одноразовая ссылка действует один час.\n\n{url}\n",
                confirmed_email,
            )
    except OSError:
        AccountLink.objects.filter(pk=link.pk, nonce=link.nonce).delete()
        raise
    return notified


def read_link(token, purpose):
    try:
        profile_id, nonce, origin = signing.loads(
            token, salt=f"{LINK_SALT}.{purpose}", max_age=LINK_EXPIRY[purpose],
        )
    except (signing.BadSignature, TypeError, ValueError) as error:
        raise InvalidAccountLink from error
    if not isinstance(profile_id, int) or origin != settings.PUBLIC_ORIGIN:
        raise InvalidAccountLink
    return profile_id, nonce


def link_record(profile_id, nonce, purpose):
    link = AccountLink.objects.filter(
        profile_id=profile_id, nonce=nonce, purpose=purpose,
        profile__email_verified_at__isnull=False, profile__user__is_active=True,
    ).first()
    if link is None:
        raise InvalidAccountLink
    return link


@transaction.atomic
def confirm_email(token, actor, password):
    profile_id, nonce = read_link(token, EMAIL_CHANGE)
    owner, profile = locked_account(profile_id)
    if actor.pk != owner.pk:
        raise PermissionDenied
    link = link_record(profile_id, nonce, EMAIL_CHANGE)
    if not check_password(password, owner.password):
        raise AccountConflict("Введите текущий пароль этой учётной записи.")
    profile.email = link.new_email
    profile.email_verified_at = timezone.now()
    try:
        with transaction.atomic():
            profile.save(update_fields=["email", "email_verified_at"])
    except IntegrityError as error:
        raise AccountConflict("Этот адрес уже используется другой учётной записью.") from error
    AccountLink.objects.filter(profile=profile).delete()


@transaction.atomic
def reset_password(token, form_class, fields):
    profile_id, nonce = read_link(token, PASSWORD_RESET)
    owner, profile = locked_account(profile_id)
    link_record(profile_id, nonce, PASSWORD_RESET)
    form = form_class(owner, fields)
    if form.is_valid():
        form.save()
        AccountLink.objects.filter(profile=profile).delete()
    return form


@transaction.atomic
def change_password(profile_id, actor, form_class, fields):
    owner, profile = locked_account(profile_id)
    if owner.pk != actor.pk:
        raise PermissionDenied
    form = form_class(owner, fields)
    if form.is_valid():
        form.save()
        AccountLink.objects.filter(profile=profile).delete()
    return form
