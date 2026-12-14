from django.conf import settings
from django.db import models
from django.db.models import Q

from identifiers import PROFILE_DIGITS
from identifiers.models import NumberedRecord


class AccessProfile(NumberedRecord):
    number = models.CharField(max_length=PROFILE_DIGITS, unique=True, editable=False)

    class Role(models.TextChoices):
        EMPLOYEE = "employee", "Сотрудник"
        ADMINISTRATOR = "administrator", "Администратор"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="access_profile")
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=160, blank=True)
    avatar = models.BinaryField(null=True, editable=False)
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.EMPLOYEE)
    email_verified_at = models.DateTimeField(null=True)
    approved_at = models.DateTimeField(null=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+",
    )
    first_admin = models.BooleanField(null=True, unique=True, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(approved_at__isnull=True, approved_by__isnull=True)
                    | Q(approved_at__isnull=False, approved_by__isnull=False, email_verified_at__isnull=False)
                ),
                name="access_approval_requires_verified_email",
            ),
            models.CheckConstraint(
                condition=Q(first_admin__isnull=True) | Q(first_admin=True, role="administrator"),
                name="access_first_admin_marker",
            ),
        ]

    @property
    def name(self):
        return self.display_name or self.user.get_username()

    @property
    def initials(self):
        return "".join(word[0] for word in self.name.split()[:2]).upper()

    @property
    def is_approved(self):
        return self.email_verified_at is not None and self.approved_at is not None


class AccountLink(models.Model):
    class Purpose(models.TextChoices):
        EMAIL_CHANGE = "email", "Смена почты"
        PASSWORD_RESET = "password", "Восстановление пароля"

    profile = models.ForeignKey(AccessProfile, on_delete=models.CASCADE, related_name="account_links")
    purpose = models.CharField(max_length=8, choices=Purpose.choices)
    nonce = models.UUIDField()
    new_email = models.EmailField(blank=True)
    requested_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["profile", "purpose"], name="accounts_one_link_per_purpose"),
        ]


class Appeal(models.Model):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="appeals")
    subject = models.CharField(max_length=140)
    message = models.TextField(max_length=3000)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
