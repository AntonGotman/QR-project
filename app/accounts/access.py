from django.contrib.auth.decorators import login_required, permission_required

VIEW_INSTANCE = "catalog.view_instance"
TAKE_INSTANCE = "catalog.take_instance"


def employee_required(view):
    return login_required(permission_required(VIEW_INSTANCE, raise_exception=True)(view))


def can_take_instance(user):
    return user.has_perms((VIEW_INSTANCE, TAKE_INSTANCE))
