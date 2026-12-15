from functools import wraps

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import Permission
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


def catalog_access_required(view):
    @login_required
    @wraps(view)
    def protected(request, *args, **kwargs):
        user = request.user
        if not approved_for(user, AccessProfile.Role.ADMINISTRATOR) and not (
            approved_for(user, AccessProfile.Role.EMPLOYEE) and user.has_perm(VIEW_INSTANCE)
        ):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return protected


def grant_employee_permissions(user):
    permissions = Permission.objects.filter(
        content_type__app_label="catalog",
        codename__in=[permission.split(".")[1] for permission in EMPLOYEE_PERMISSIONS],
    )
    user.user_permissions.add(*permissions)


def role_required(role, permission=None):
    def decorate(view):
        @login_required
        @wraps(view)
        def protected(request, *args, **kwargs):
            if not approved_for(request.user, role) or (permission and not request.user.has_perm(permission)):
                raise PermissionDenied
            return view(request, *args, **kwargs)
        return protected
    return decorate


employee_required = role_required(AccessProfile.Role.EMPLOYEE, VIEW_INSTANCE)
administrator_required = role_required(AccessProfile.Role.ADMINISTRATOR)


def can_take_instance(user):
    return approved_for(user, AccessProfile.Role.EMPLOYEE) and user.has_perms(EMPLOYEE_PERMISSIONS)


class RoleBackend(ModelBackend):
    def has_perm(self, user_obj, perm, obj=None):
        # Existing inventory commands also check these permissions inside transactions.
        if perm in EMPLOYEE_PERMISSIONS and not approved_for(user_obj, AccessProfile.Role.EMPLOYEE):
            return False
        return super().has_perm(user_obj, perm, obj)
