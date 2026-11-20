import os

from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from accounts.forms import canonical
from accounts.models import User


class Command(BaseCommand):
    help = "Создать защищённый admin при первом запуске, сохранив существующий пароль."

    def handle(self, *args, **options):
        existing = User.objects.filter(username="admin").first()
        if existing:
            if not existing.is_superuser:
                raise CommandError("Логин admin занят обычной записью.")
            return
        password = os.environ.get("ADMIN_PASSWORD")
        email = canonical(os.environ.get("ADMIN_EMAIL", ""))
        if not password or not email:
            raise CommandError("Задайте ADMIN_PASSWORD и ADMIN_EMAIL.")
        validate_email(email)
        validate_password(password)
        user, _ = User.objects.get_or_create(
            username="admin",
            defaults={
                "password": make_password(password),
                "email": email,
                "full_name": "Администратор",
                "is_superuser": True,
                "is_staff": True,
                "status": User.Status.ACTIVE,
            },
        )
        if not user.is_superuser:
            raise CommandError("Логин admin занят обычной записью.")
