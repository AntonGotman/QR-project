from django.contrib.auth.decorators import login_required, permission_required

VIEW_INSTANCE = "catalog.view_instance"


def employee_required(view):
    return login_required(permission_required(VIEW_INSTANCE, raise_exception=True)(view))
