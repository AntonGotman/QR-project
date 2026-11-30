from django.db import transaction
from django.utils import timezone

from .access import grant_employee_permissions
from .models import AccessProfile


class EmailNotVerified(Exception):
    pass


@transaction.atomic
def approve_employee(profile_id, administrator):
    profile = AccessProfile.objects.select_for_update().get(
        pk=profile_id, role=AccessProfile.Role.EMPLOYEE,
    )
    if profile.email_verified_at is None:
        raise EmailNotVerified
    if profile.approved_at is None:
        profile.approved_at = timezone.now()
        profile.approved_by = administrator
        profile.save(update_fields=["approved_at", "approved_by"])
        grant_employee_permissions(profile.user)
