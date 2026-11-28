from inventory.labels import qr_svg
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .forms import AvatarForm, CodeForm, LoginForm, RegistrationForm, canonical
from .models import Avatar, Registration, User
from .services import CODE_TTL, MAX_ATTEMPTS, allow_attempt, digest, send_code


def form_page(request, title, form, button, **context):
    return render(
        request,
        "form.html",
        {"title": title, "form": form, "button": button, **context},
    )


@require_http_methods(["GET", "POST"])
def sign_in(request):
    if request.user.is_authenticated:
        return redirect("profile")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        username = canonical(form.cleaned_data["username"])
        if not allow_attempt(
            "login-ip", request.META["REMOTE_ADDR"], 60, 600
        ) or not allow_attempt("login-name", username, 15, 600):
            form.add_error(
                None, "Слишком много попыток. Повторите вход через 10 минут."
            )
        else:
            user = authenticate(
                request, username=username, password=form.cleaned_data["password"]
            )
            if user:
                login(request, user)
                destination = request.GET.get("next", "")
                if url_has_allowed_host_and_scheme(
                    destination, {request.get_host()}, require_https=request.is_secure()
                ):
                    return redirect(destination)
                return redirect("profile")
            form.add_error(None, "Не удалось войти. Проверьте логин и пароль.")
    return form_page(request, "Вход в систему", form, "Войти", sign_in=True)


@require_POST
def sign_out(request):
    logout(request)
    return redirect("login")


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("profile")
    form = RegistrationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        ip = request.META["REMOTE_ADDR"]
        if not allow_attempt("register-ip", ip, 30, 3600):
            form.add_error(None, "Лимит регистраций исчерпан. Повторите через час.")
        else:
            Registration.objects.filter(
                created_at__lt=timezone.now() - timedelta(days=1)
            ).delete()
            data = dict(form.cleaned_data)
            data.pop("password_confirmation")
            data["password"] = make_password(data["password"])
            application = Registration.objects.create(**data)
            request.session["application"] = str(application.pk)
            error = send_code(application.pk, ip)
            if error:
                messages.error(request, error)
            return redirect("verify")
    return form_page(request, "Регистрация", form, "Получить код", registration=True)


@require_http_methods(["GET", "POST"])
def verify(request):
    if request.user.is_authenticated:
        return redirect("profile")
    pk = request.session.get("application")
    application = Registration.objects.filter(
        pk=pk, created_at__gte=timezone.now() - timedelta(days=1)
    ).first()
    if not application:
        return redirect("register")
    if request.method == "POST" and request.POST.get("action") == "resend":
        error = send_code(pk, request.META["REMOTE_ADDR"])
        messages.info(request, error or "Новый код отправлен.")
        return redirect("verify")
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            row = Registration.objects.select_for_update().filter(pk=pk).first()
            if not row:
                return redirect("login")
            if (
                not row.sent_at
                or timezone.now() >= row.sent_at + CODE_TTL
                or row.attempts >= MAX_ATTEMPTS
            ):
                form.add_error(None, "Запросите новый код.")
            elif not constant_time_compare(
                row.code_digest, digest(str(row.pk), form.cleaned_data["code"])
            ):
                row.attempts += 1
                row.save(update_fields=["attempts"])
                form.add_error("code", "Код не подошёл. Проверьте код в последнем письме и введите его снова.")
            else:
                try:
                    with transaction.atomic():
                        user = User.objects.create(
                            **{
                                name: getattr(row, name)
                                for name in (
                                    "username",
                                    "email",
                                    "password",
                                    "full_name",
                                    "birth_date",
                                    "position",
                                )
                            }
                        )
                except IntegrityError:
                    form.add_error(
                        None, "Логин или адрес уже занят. Начните регистрацию заново."
                    )
                else:
                    row.delete()
                    request.session.pop("application", None)
                    login(request, user)
                    return redirect("profile")
    return form_page(
        request,
        "Подтверждение почты",
        form,
        "Подтвердить адрес",
        description=f"Введите шестизначный код из письма на {application.email}.",
        verify=True,
    )


@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    form = AvatarForm()
    if request.method == "POST":
        with transaction.atomic():
            owner = User.objects.select_for_update().get(pk=request.user.pk)
            if owner.status in (User.Status.BLOCKED, User.Status.DELETED):
                request.user = owner
                return render(request, "restricted.html", status=403)
            if request.POST.get("action") == "remove_avatar":
                Avatar.objects.filter(user=owner).delete()
                return redirect("profile")
            form = AvatarForm(request.POST, request.FILES)
            if form.is_valid():
                Avatar.objects.update_or_create(
                    user=owner, defaults={"image": form.cleaned_data["picture"]}
                )
                return redirect("profile")
    demands = []
    if request.user.status == User.Status.ACTIVE and request.user.finish_required:
        demands = (
            request.user.notices.filter(kind="finish", released_at=None)
            .select_related("sender")
            .order_by("created_at", "pk")
        )
    return render(request, "profile.html", {
        "demands": demands,
        "avatar_form": form,
        "has_avatar": Avatar.objects.filter(user=request.user).exists(),
    })


@login_required
@never_cache
def personal_qr(request):
    return qr_svg("employee", request.user.us)


@login_required
@never_cache
def personal_label(request):
    """Preview only the authenticated user's own identification label."""
    return render(request, "employee_label.html", {"person": request.user, "own_label": True})


@login_required
@never_cache
def employee_status(request, us):
    person = get_object_or_404(User, us=us)
    if person == request.user:
        return redirect("profile")
    if request.user.can_manage:
        return redirect("account", pk=person.pk)
    if not request.user.can_work:
        return render(request, "restricted.html", status=403)
    return render(request, "employee_status.html", {"person": person})


def external_employee(request, us):
    return redirect("scanner")


def external_us(request, pk):
    return redirect("scanner")

@login_required
@never_cache
def avatar(request, pk):
    if request.user.pk != pk and not request.user.can_manage:
        return HttpResponseForbidden()
    avatars = Avatar.objects.filter(user_id=pk)
    if not request.user.is_superuser:
        avatars = avatars.exclude(user__status=User.Status.DELETED)
    image = avatars.values_list("image", flat=True).first()
    if image is None:
        raise Http404
    return HttpResponse(bytes(image), content_type="image/jpeg")
