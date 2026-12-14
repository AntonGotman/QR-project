from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from identifiers.models import NumberUnavailable

from .access import administrator_required, employee_required, profile_for
from .approval import EmailNotVerified, approve_employee
from .forms import RegistrationForm
from .models import AccessProfile
from .registration import InvalidVerificationLink, read_verification_link, register_employee, send_verification, verify_email


def deliver_verification(request, profile):
    try:
        send_verification(profile)
    except OSError:
        request.session["mail_failed"] = True
    else:
        request.session["mail_failed"] = False


@require_http_methods(["GET", "HEAD", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("access_status")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            profile = register_employee(form)
        except NumberUnavailable as error:
            form.add_error(None, str(error))
        except IntegrityError:
            form.add_error(None, "Логин или электронная почта уже используются.")
        else:
            login(request, profile.user)
            deliver_verification(request, profile)
            return redirect("access_status")
    return render(request, "accounts/register.html", {"form": form})


@login_required
@require_safe
@never_cache
def access_status(request):
    return render(request, "accounts/status.html", {
        "profile": profile_for(request.user),
        "mail_failed": request.session.get("mail_failed", False),
    })


@login_required
@require_POST
def resend_email(request):
    profile = profile_for(request.user)
    if profile is not None and profile.email_verified_at is None:
        deliver_verification(request, profile)
    return redirect("access_status")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def verification(request, token):
    try:
        if request.method == "POST":
            verify_email(token, request.user.pk)
            return redirect("email_verified")
        profile_id, email = read_verification_link(token)
        profile = AccessProfile.objects.filter(pk=profile_id, email=email).first()
        if profile is None:
            raise InvalidVerificationLink
        if profile.user_id != request.user.pk:
            raise PermissionDenied
    except InvalidVerificationLink:
        return render(request, "accounts/verify_email.html", {"invalid": True}, status=400)
    return render(request, "accounts/verify_email.html")


@require_safe
def verified(request):
    return render(request, "accounts/email_verified.html")


@employee_required
@require_safe
@never_cache
def work(request):
    return render(request, "accounts/work.html")


@administrator_required
@require_safe
@never_cache
def requests_for_approval(request):
    pending = AccessProfile.objects.filter(
        role=AccessProfile.Role.EMPLOYEE, email_verified_at__isnull=False, approved_at__isnull=True,
    ).select_related("user").order_by("email_verified_at", "pk")
    return render(request, "accounts/approval.html", {"pending": pending})


@administrator_required
@require_POST
def approve(request, profile_id):
    try:
        approve_employee(profile_id, request.user)
    except AccessProfile.DoesNotExist as error:
        raise Http404 from error
    except EmailNotVerified:
        return render(request, "accounts/approval.html", {"unverified": True}, status=409)
    if request.POST.get("from_profile") == "1":
        return redirect("user_profile", profile_id=profile_id)
    return redirect("approval_queue")
