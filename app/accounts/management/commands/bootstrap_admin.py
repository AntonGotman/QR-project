import getpass
import os
import sys

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.utils import timezone

from accounts.models import AccessProfile
from identifiers.models import NumberUnavailable


class Command(BaseCommand):
    help = "Create the installation's first administrator."

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--email", required=True)

    def handle(self, *args, username, email, **options):
        email = email.strip().lower()
        first = AccessProfile.objects.filter(first_admin=True).select_related("user").first()
        if first is not None:
            if first.user.get_username() != username or first.email != email:
                raise CommandError("Первый администратор уже существует.")
            self.stdout.write("Первый администратор уже создан.")
            return

        password = os.getenv("QRTRAIL_FIRST_ADMIN_PASSWORD")
        if not password:
            if not sys.stdin.isatty():
                raise CommandError("Задайте QRTRAIL_FIRST_ADMIN_PASSWORD или запустите команду интерактивно.")
            password = getpass.getpass("Пароль первого администратора: ")
            if password != getpass.getpass("Повторите пароль: "):
                raise CommandError("Пароли не совпадают.")

        user = get_user_model()(username=username)
        try:
            if len(email) > AccessProfile._meta.get_field("email").max_length:
                raise ValidationError("Адрес электронной почты слишком длинный.")
            validate_email(email)
            user.full_clean(exclude=["password"])
            validate_password(password, user)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        user.set_password(password)

        try:
            with transaction.atomic():
                user.save()
                now = timezone.now()
                AccessProfile.objects.create(
                    user=user, email=email, role=AccessProfile.Role.ADMINISTRATOR,
                    email_verified_at=now, approved_at=now, approved_by=user, first_admin=True,
                )
        except NumberUnavailable as error:
            raise CommandError(str(error)) from error
        except IntegrityError as error:
            raise CommandError("Первый администратор уже создан либо логин или адрес заняты.") from error
        self.stdout.write("Первый администратор создан.")
