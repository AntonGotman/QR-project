from django.conf import settings
from django.db import models
from django.db.models import Q


class AccessProfile(models.Model):
    class Role(models.TextChoices):
        EMPLOYEE = "employee", "Сотрудник"
        ADMINISTRATOR = "administrator", "Администратор"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="access_profile")
    email = models.EmailField(unique=True)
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
    def is_approved(self):
        return self.email_verified_at is not None and self.approved_at is not None
