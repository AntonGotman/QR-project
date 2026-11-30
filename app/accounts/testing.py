from django.utils import timezone

from .models import AccessProfile


def create_approved_profile(user):
    now = timezone.now()
    return AccessProfile.objects.create(
        user=user, email=f"{user.get_username()}@example.test",
        email_verified_at=now, approved_at=now, approved_by=user,
    )
