from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .access import administrator_required, approved_for, employee_required
from .forms import AppealForm
from .models import AccessProfile, Appeal


def accessible_appeals(user):
    queryset = Appeal.objects.select_related("author").order_by("-created_at")
    if approved_for(user, AccessProfile.Role.ADMINISTRATOR):
        return queryset
    if not user.has_perm("catalog.view_instance"):
        raise PermissionDenied
    return queryset.filter(author=user)


@login_required
@require_safe
@never_cache
def appeals(request):
    return render(request, "accounts/appeals.html", {
        "appeals": accessible_appeals(request.user),
        "can_create": request.user.has_perm("catalog.view_instance"),
    })


@login_required
@require_safe
@never_cache
def appeal_detail(request, appeal_id):
    return render(request, "accounts/appeal_detail.html", {
        "appeal": get_object_or_404(accessible_appeals(request.user), pk=appeal_id),
    })


@employee_required
@require_http_methods(["GET", "HEAD", "POST"])
def create_appeal(request):
    form = AppealForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        appeal = form.save(commit=False)
        appeal.author = request.user
        appeal.save()
        return redirect("appeal_detail", appeal_id=appeal.pk)
    return render(request, "accounts/account_form.html", {"form": form, "title": "Новое обращение", "submit": "Отправить"})


@administrator_required
@require_POST
def resolve_appeal(request, appeal_id):
    appeal = get_object_or_404(Appeal, pk=appeal_id)
    Appeal.objects.filter(pk=appeal.pk, resolved_at__isnull=True).update(
        resolved_by=request.user, resolved_at=timezone.now(),
    )
    return redirect("appeal_detail", appeal_id=appeal.pk)
