import qrcode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm, SetPasswordForm
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from identifiers import PROFILE_DIGITS
from photos import oriented_photo, webp

from .access import administrator_required, approved_for, profile_for
from .forms import AdminProfileForm, ConfirmAccountForm, EmailChangeForm, LoginForm, PhotoForm, ProfileForm
from .models import AccessProfile, AccountLink
from .security import (
    EMAIL_CHANGE, LINK_EXPIRY, PASSWORD_RESET, AccountConflict, InvalidAccountLink, change_password,
    confirm_email, deliver_link, link_record, locked_account, may_manage_account, read_link, reset_password,
)


def landing_for(user):
    profile = profile_for(user)
    if profile and profile.is_approved:
        if profile.role == AccessProfile.Role.ADMINISTRATOR:
            return "catalog"
        if user.has_perm("catalog.view_instance"):
            return "employee_catalog"
    return "access_status"


class AccountLoginView(LoginView):
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def get_default_redirect_url(self):
        return reverse(landing_for(self.request.user))


@require_safe
def home(request):
    return redirect(landing_for(request.user) if request.user.is_authenticated else "login")


def own_profile(user):
    profile = profile_for(user)
    if profile is None or profile.email_verified_at is None:
        raise PermissionDenied
    return profile


def profile_record(request, profile_id=None):
    if profile_id is None:
        return own_profile(request.user)
    if not approved_for(request.user, AccessProfile.Role.ADMINISTRATOR):
        if profile_id == own_profile(request.user).pk:
            return own_profile(request.user)
        raise PermissionDenied
    return get_object_or_404(AccessProfile.objects.select_related("user").defer("avatar"), pk=profile_id)


def profile_destination(profile, actor):
    if actor.pk == profile.user_id:
        return reverse("profile")
    return reverse("user_profile", args=[profile.pk])


@login_required
@require_safe
@never_cache
def profile_page(request, profile_id=None):
    profile = profile_record(request, profile_id)
    pending_change = AccountLink.objects.filter(
        profile=profile, purpose=EMAIL_CHANGE, requested_at__gte=timezone.now() - LINK_EXPIRY[EMAIL_CHANGE],
    ).exists()
    return render(request, "accounts/profile.html", {
        "target": profile, "own": profile.user_id == request.user.pk, "pending_change": pending_change,
    })


@administrator_required
@require_safe
@never_cache
def users(request):
    queryset = AccessProfile.objects.select_related("user").defer("avatar").annotate(
        has_avatar=Q(avatar__isnull=False) & ~Q(avatar=b""),
    ).order_by("user__username")
    query = request.GET.get("q", "").strip()
    if query:
        match = Q(display_name__icontains=query) | Q(user__username__icontains=query) | Q(email__icontains=query)
        digits = query.upper().removeprefix("US").strip().removeprefix("-").strip()
        if digits.isascii() and digits.isdecimal() and len(digits) <= PROFILE_DIGITS:
            match |= Q(number__contains=digits)
        queryset = queryset.filter(match)
    role = request.GET.get("role", "")
    if role in AccessProfile.Role.values:
        queryset = queryset.filter(role=role)
    status = request.GET.get("status", "")
    statuses = {
        "open": ("Доступ открыт", Q(user__is_active=True, approved_at__isnull=False, email_verified_at__isnull=False)),
        "pending": ("Ожидает одобрения", Q(user__is_active=True, approved_at__isnull=True, email_verified_at__isnull=False)),
        "unverified": ("Почта не подтверждена", Q(user__is_active=True, email_verified_at__isnull=True)),
        "closed": ("Доступ закрыт", Q(user__is_active=False)),
    }
    if status in statuses:
        queryset = queryset.filter(statuses[status][1])
    return render(request, "accounts/users.html", {
        "status": status, "statuses": [(key, label) for key, (label, _) in statuses.items()],
        "query": query, "role": role, "roles": AccessProfile.Role.choices,
        "pending_users": queryset.filter(role=AccessProfile.Role.EMPLOYEE, approved_at__isnull=True),
        "active_users": queryset.filter(approved_at__isnull=False),
    })


@login_required
@require_safe
@never_cache
def avatar(request, profile_id):
    target = profile_record(request, profile_id)
    if not target.avatar:
        return HttpResponse(status=404)
    return HttpResponse(bytes(target.avatar), content_type="image/webp")


@login_required
@require_safe
@never_cache
def profile_label(request, profile_id):
    target = profile_record(request, profile_id)
    if request.GET.get("format") == "png":
        url = settings.PUBLIC_ORIGIN + reverse("user_profile", args=[target.pk])
        response = HttpResponse(content_type="image/png")
        qrcode.make(url).save(response, format="PNG")
        return response
    return render(request, "accounts/profile_label.html", {"target": target})


def save_profile(form, actor, target_id):
    with transaction.atomic():
        user, target = locked_account(target_id, require_verified=False)
        may_manage_account(actor, user)
        fields = []
        if "display_name" in form.cleaned_data:
            target.display_name = form.cleaned_data["display_name"]
            fields.append("display_name")
        photo = form.cleaned_data["avatar_file"]
        if photo or form.cleaned_data["clear_avatar"]:
            fields.append("avatar")
            target.avatar = None
        if photo:
            target.avatar = webp(oriented_photo(photo), 256)
        if "username" in form.cleaned_data:
            user.username = form.cleaned_data["username"]
            user.save(update_fields=["username"])
        target.save(update_fields=fields)


@login_required
@require_POST
def change_photo(request):
    target = own_profile(request.user)
    form = PhotoForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            save_profile(form, request.user, target.pk)
        except (OSError, ValueError):
            messages.error(request, "Не удалось обработать фото. Выберите другое изображение.")
    else:
        messages.error(request, " ".join(message for errors in form.errors.values() for message in errors))
    return redirect("profile")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def edit_profile(request):
    return edit_account(request, own_profile(request.user))


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def edit_user(request, profile_id):
    return edit_account(request, profile_record(request, profile_id), administrator=True)


def edit_account(request, target, *, administrator=False):
    form_class = AdminProfileForm if administrator else ProfileForm
    form = form_class(request.POST or None, request.FILES or None, instance=target)
    if request.method == "POST" and form.is_valid():
        try:
            save_profile(form, request.user, target.pk)
        except IntegrityError:
            form.add_error("username", "Этот логин уже используется.")
        except (OSError, ValueError):
            form.add_error("avatar_file", "Не удалось обработать фото. Выберите другое изображение.")
        else:
            messages.success(request, "Профиль сохранён.")
            return redirect(profile_destination(target, request.user))
    return render(request, "accounts/profile_edit.html", {
        "form": form, "target": target, "admin_edit": administrator,
        "back": profile_destination(target, request.user),
    })


@login_required
@require_safe
def user_guide(request):
    own_profile(request.user)
    return render(request, "accounts/user_guide.html")


@login_required
@require_safe
def preferences(request):
    own_profile(request.user)
    return render(request, "accounts/preferences.html")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def request_email_change(request, profile_id=None):
    if profile_id is not None and not approved_for(request.user, AccessProfile.Role.ADMINISTRATOR):
        raise PermissionDenied
    target = profile_record(request, profile_id)
    form = EmailChangeForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        try:
            notified = deliver_link(request.user, target.pk, EMAIL_CHANGE, form.cleaned_data["email"])
        except AccountConflict as error:
            form.add_error("email", str(error))
        except OSError:
            form.add_error(None, "Не удалось отправить письмо на новый адрес. Прежний адрес действует. Попробуйте ещё раз.")
        else:
            if notified:
                messages.success(request, "На новую почту отправлена ссылка, на прежнюю — уведомление.")
            else:
                messages.warning(request, "Ссылка отправлена на новый адрес. Уведомление на прежний адрес не отправлено.")
            return redirect(profile_destination(target, request.user))
    return render(request, "accounts/account_form.html", {
        "form": form, "title": "Смена электронной почты", "target": target,
        "description": "Прежний адрес получит уведомление. Новый подтверждает владелец учётной записи своим паролем.",
    })


@sensitive_post_parameters("password")
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def confirm_email_change(request, token):
    try:
        profile_id, nonce = read_link(token, EMAIL_CHANGE)
        if own_profile(request.user).pk != profile_id:
            raise PermissionDenied
        link = link_record(profile_id, nonce, EMAIL_CHANGE)
        form = ConfirmAccountForm(request.POST if request.method == "POST" else None)
        if form.is_valid():
            try:
                confirm_email(token, request.user, form.cleaned_data["password"])
            except AccountConflict as error:
                form.add_error("password", str(error))
            else:
                messages.success(request, "Электронная почта обновлена.")
                return redirect("profile")
    except InvalidAccountLink:
        return invalid_link(request)
    return render(request, "accounts/account_form.html", {
        "form": form, "title": "Подтвердите новый адрес",
        "description": f"Подтверждение адреса {link.new_email}.",
        "submit": "Подтвердить почту",
    })


@administrator_required
@require_POST
def send_password_reset(request, profile_id):
    target = profile_record(request, profile_id)
    try:
        deliver_link(request.user, target.pk, PASSWORD_RESET)
    except AccountConflict as error:
        messages.error(request, str(error))
    except OSError:
        messages.error(request, "Письмо не отправлено. Попробуйте ещё раз.")
    else:
        messages.success(request, "Письмо отправлено на подтверждённую почту пользователя.")
    return redirect("edit_user", profile_id=profile_id)


@require_safe
@never_cache
def open_password_reset(request, token):
    try:
        profile_id, nonce = read_link(token, PASSWORD_RESET)
        link_record(profile_id, nonce, PASSWORD_RESET)
    except InvalidAccountLink:
        return invalid_link(request)
    request.session["password_reset_link"] = token
    return redirect("set_password")


@sensitive_post_parameters()
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def set_password(request):
    token = request.session.get("password_reset_link", "")
    try:
        profile_id, nonce = read_link(token, PASSWORD_RESET)
        link = link_record(profile_id, nonce, PASSWORD_RESET)
        form = SetPasswordForm(link.profile.user)
        if request.method == "POST":
            form = reset_password(token, SetPasswordForm, request.POST)
            if form.is_valid():
                request.session.pop("password_reset_link", None)
                messages.success(request, "Пароль обновлён. Войдите с новым паролем.")
                return redirect("login")
    except InvalidAccountLink:
        request.session.pop("password_reset_link", None)
        return invalid_link(request)
    return render(request, "accounts/account_form.html", {"form": form, "title": "Установить новый пароль"})


@sensitive_post_parameters()
@login_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def edit_password(request):
    profile = own_profile(request.user)
    form = PasswordChangeForm(request.user)
    if request.method == "POST":
        form = change_password(profile.pk, request.user, PasswordChangeForm, request.POST)
        if form.is_valid():
            update_session_auth_hash(request, form.user)
            messages.success(request, "Пароль изменён.")
            return redirect("profile")
    return render(request, "accounts/account_form.html", {"form": form, "title": "Изменить пароль"})


def invalid_link(request):
    return render(request, "accounts/account_form.html", {
        "title": "Ссылка недействительна", "description": "Проверьте последнее письмо или запросите новую ссылку.",
    }, status=400)
