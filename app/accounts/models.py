import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Status(models.TextChoices):
        WAITING = "waiting", "Ожидает подтверждения"
        ACTIVE = "active", "Активен"
        BLOCKED = "blocked", "Заблокирован"

    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    birth_date = models.DateField(
        null=True
    )  # Bootstrap account has no personal record.
    position = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.WAITING)
    block_reason = models.CharField(max_length=240, blank=True)
    finish_required = models.BooleanField(default=False)
    pending_email = models.EmailField(blank=True)
    email_nonce = models.CharField(max_length=64, blank=True)
    reset_nonce = models.CharField(max_length=64, blank=True)

    @property
    def can_work(self):
        return self.status == self.Status.ACTIVE and not self.finish_required

    @property
    def can_manage(self):
        return self.can_work and self.is_staff


class Avatar(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True)
    image = models.BinaryField()


class Registration(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    username = models.CharField(max_length=150)
    email = models.EmailField()
    full_name = models.CharField(max_length=150)
    birth_date = models.DateField()
    position = models.CharField(max_length=120, blank=True)
    password = models.CharField(max_length=128)
    code_digest = models.CharField(max_length=64, blank=True)
    sent_at = models.DateTimeField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)


class RateLimit(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    starts_at = models.DateTimeField()
    hits = models.PositiveIntegerField(default=0)


class AuditEvent(models.Model):
    actor = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="account_actions"
    )
    subject = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name="account_events"
    )
    action = models.CharField(max_length=40)
    detail = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
