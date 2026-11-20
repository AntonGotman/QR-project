from datetime import timedelta
from io import BytesIO

import qrcode
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from qrcode.image.svg import SvgPathImage

from .forms import CodeForm, LoginForm, RegistrationForm, canonical
from .models import Registration, User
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
            form.add_error(None, "Проверьте логин и пароль.")
    return form_page(request, "Вход в мастерскую", form, "Войти", sign_in=True)


@require_POST
def sign_out(request):
    logout(request)
    return redirect("login")


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("profile")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        ip = request.META["REMOTE_ADDR"]
        if not allow_attempt("register-ip", ip, 30, 3600):
            form.add_error(None, "Лимит регистраций исчерпан. Повторите через час.")
        else:
            Registration.objects.filter(
                created_at__lt=timezone.now() - timedelta(days=1)
            ).delete()
            data = dict(form.cleaned_data)
            data["password"] = make_password(data["password"])
            application = Registration.objects.create(**data)
            request.session["application"] = str(application.pk)
            error = send_code(application.pk, ip)
            if error:
                messages.error(request, error)
            return redirect("verify")
    return form_page(request, "Регистрация", form, "Получить код")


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
                form.add_error("code", "Код не подошёл.")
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
def profile(request):
    return render(request, "profile.html")


@login_required
@never_cache
def personal_qr(request):
    url = settings.PUBLIC_ORIGIN + reverse("external_us", args=[request.user.pk])
    buffer = BytesIO()
    qrcode.make(url, image_factory=SvgPathImage).save(buffer)
    return HttpResponse(buffer.getvalue(), content_type="image/svg+xml")


@login_required
@never_cache
def workspace(request):
    if not request.user.can_work:
        return HttpResponseForbidden("Рабочий раздел недоступен для текущего статуса.")
    return render(request, "workspace.html")


def external_us(request, pk):
    return redirect("scanner")


@login_required
@require_http_methods(["GET", "POST"])
def scanner(request):
    if not request.user.can_manage:
        return render(request, "scanner.html", status=403)
    if request.method == "POST":
        value = request.POST.get("code", "")
        prefix = settings.PUBLIC_ORIGIN + reverse("external_us", args=[0]).removesuffix(
            "0/"
        )
        number = value.removeprefix(prefix).removesuffix("/")
        if (
            value.startswith(prefix)
            and number.isascii()
            and number.isdigit()
            and len(number) <= 18
            and User.objects.filter(pk=int(number)).exists()
        ):
            return redirect("account", pk=int(number))
        messages.error(
            request, "Неизвестный персональный QR. Отсканируйте метку сотрудника."
        )
    return render(request, "scanner.html")
