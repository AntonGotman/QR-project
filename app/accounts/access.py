from functools import wraps

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import AccessProfile

VIEW_INSTANCE = "catalog.view_instance"
TAKE_INSTANCE = "catalog.take_instance"
EMPLOYEE_PERMISSIONS = frozenset({VIEW_INSTANCE, TAKE_INSTANCE})


def profile_for(user):
    if user.is_authenticated and user.is_active:
        return getattr(user, "access_profile", None)
    return None


def approved_for(user, role):
    profile = profile_for(user)
    return profile is not None and profile.role == role and profile.is_approved


def role_required(role):
    def decorate(view):
        @login_required
        @wraps(view)
        def protected(request, *args, **kwargs):
            if not approved_for(request.user, role):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return protected
    return decorate


employee_required = role_required(AccessProfile.Role.EMPLOYEE)
administrator_required = role_required(AccessProfile.Role.ADMINISTRATOR)


def can_take_instance(user):
    return approved_for(user, AccessProfile.Role.EMPLOYEE)


class RoleBackend(ModelBackend):
    def has_perm(self, user_obj, perm, obj=None):
        # Existing inventory commands also check these permissions inside transactions.
        if perm in EMPLOYEE_PERMISSIONS:
            return obj is None and approved_for(user_obj, AccessProfile.Role.EMPLOYEE)
        return super().has_perm(user_obj, perm, obj)
