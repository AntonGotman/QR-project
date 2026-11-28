from functools import wraps
from secrets import token_urlsafe

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.http import Http404, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.crypto import constant_time_compare
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import ProfileForm
from .models import Avatar, AuditEvent, User
from .services import deliver, digest
from .views import form_page


def manager_only(view):
    @wraps(view)
    @login_required
    def checked(request, *args, **kwargs):
        if not request.user.can_manage:
            return HttpResponseForbidden("Требуются права активного администратора.")
        return view(request, *args, **kwargs)

    return checked


@manager_only
def people(request):
    waiting = request.GET.get("status") == User.Status.WAITING
    people = User.objects.annotate(has_list_avatar=Exists(Avatar.objects.filter(user_id=OuterRef("pk")))).order_by("full_name", "pk")
    if not request.user.is_superuser:
        people = people.exclude(status=User.Status.DELETED)
    if waiting:
        people = people.filter(status=User.Status.WAITING)
    return render(request, "people.html", {"people": people, "waiting": waiting})


def send_link(user, kind, address):
    nonce = token_urlsafe(32)
    token = signing.dumps([user.pk, kind, nonce], salt="account-link")
    url = settings.PUBLIC_ORIGIN + reverse("link", args=[kind]) + "#" + token
    subject = (
        "Восстановление пароля" if kind == "reset" else "Подтверждение нового адреса"
    )
    if not deliver(address, subject, f"{url}\nСсылка действует 30 минут."):
        return False
    setattr(user, kind + "_nonce", digest(kind, nonce))
    return True


@manager_only
@require_http_methods(["GET", "POST"])
@transaction.atomic
def account(request, pk):
    if request.method == "POST":
        from inventory.services import lock_catalog

        lock_catalog()
        locked = {
            u.pk: u
            for u in User.objects.select_for_update()
            .filter(pk__in=[request.user.pk, pk])
            .order_by("pk")
        }
        actor = locked[request.user.pk]
        if not actor.can_manage:
            return HttpResponseForbidden()
        subject = locked.get(pk)
    else:
        actor = request.user
        subject = User.objects.filter(pk=pk).first()
    if subject is None:
        raise Http404
    if subject.status == User.Status.DELETED:
        if request.method == "POST":
            return HttpResponseForbidden("Удалённый профиль доступен только для просмотра.")
        return render(request, "employee_status.html", {"person": subject})
    form = ProfileForm(initial=subject.__dict__, subject=subject)
    if request.method == "POST":
        action = request.POST.get("action")
        if subject.is_superuser and (
            actor != subject or action not in ("edit", "reset")
        ):
            AuditEvent.objects.create(
                actor=actor, subject=subject, action="protected_denied"
            )
            return HttpResponseForbidden("Учётная запись admin защищена.")
        if action == "delete":
            if not actor.is_superuser:
                return HttpResponseForbidden()
            if request.POST.get("confirm_us") != subject.us:
                return HttpResponseBadRequest("Для подтверждения введите US сотрудника.")
            from inventory.models import Transfer

            if subject.held_items.exists() or Transfer.objects.filter(
                Q(sender=subject) | Q(receiver=subject), state=Transfer.State.WAITING
            ).exists():
                return render(request, "deletion_pending.html", {"person": subject}, status=409)
            subject.status = User.Status.DELETED
            subject.is_active = False
            subject.email_nonce = subject.reset_nonce = ""
            subject.set_unusable_password()
            subject.save()
            AuditEvent.objects.create(actor=actor, subject=subject, action=action)
            return redirect("account", pk=pk)
        if action == "edit":
            form = ProfileForm(request.POST, subject=subject)
            if form.is_valid():
                data = dict(form.cleaned_data)
                email = data.pop("email")
                if subject.is_superuser and data["username"] != "admin":
                    AuditEvent.objects.create(
                        actor=actor, subject=subject, action="protected_denied"
                    )
                    return HttpResponseForbidden()
                if email != subject.email and not send_link(subject, "email", email):
                    form.add_error("email", "Почта недоступна. Повторите сохранение.")
                else:
                    if email != subject.email:
                        subject.pending_email = email
                    else:
                        subject.email_nonce = subject.pending_email = ""
                    for field, value in data.items():
                        setattr(subject, field, value)
                    try:
                        with transaction.atomic():
                            subject.save()
                    except IntegrityError:
                        form.add_error(None, "Логин или адрес уже занят.")
                    else:
                        AuditEvent.objects.create(
                            actor=actor, subject=subject, action="edit"
                        )
                        messages.success(request, "Профиль сохранён.")
                        return redirect("account", pk=pk)
        elif action in ("activate", "deactivate", "block", "promote", "demote", "reset"):
            if action == "activate":
                subject.status = User.Status.ACTIVE
                subject.block_reason = ""
            elif action == "deactivate":
                if subject.status != User.Status.ACTIVE:
                    return HttpResponseBadRequest("Деактивировать можно только активный профиль.")
                from inventory.transfers import cancel_for_user

                cancel_for_user(subject.pk, "Профиль участника деактивирован.")
                subject.status = User.Status.WAITING
            elif action == "block":
                reason = request.POST.get("reason", "").strip()
                if not reason or len(reason) > 240:
                    return HttpResponseBadRequest(
                        "Укажите причину длиной до 240 символов."
                    )
                from inventory.transfers import cancel_for_user

                cancel_for_user(subject.pk, "Участник заблокирован.")
                subject.status, subject.block_reason = User.Status.BLOCKED, reason
            elif action in ("promote", "demote"):
                if subject.status != User.Status.ACTIVE:
                    return HttpResponseBadRequest("Сначала активируйте пользователя.")
                subject.is_staff = action == "promote"
            elif not send_link(subject, "reset", subject.email):
                messages.error(request, "Почта недоступна. Повторите отправку.")
                return redirect("account", pk=pk)
            subject.save()
            AuditEvent.objects.create(
                actor=actor,
                subject=subject,
                action=action,
                detail=subject.block_reason if action == "block" else "",
            )
            messages.success(
                request,
                "Письмо отправлено." if action == "reset" else "Доступ обновлён.",
            )
            return redirect("account", pk=pk)
        else:
            return HttpResponseBadRequest("Неизвестное действие.")
    from inventory.models import Transfer

    pending = Transfer.objects.filter(
        Q(sender=subject) | Q(receiver=subject), state=Transfer.State.WAITING
    ).select_related("sender", "receiver")
    return render(request, "account.html", {
        "person": subject,
        "form": form,
        "pending_transfers": pending,
        "has_avatar": Avatar.objects.filter(user=subject).exists(),
    })



@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def link(request, kind):
    if kind not in ("reset", "email"):
        return HttpResponseBadRequest()
    title = "Новый пароль" if kind == "reset" else "Подтвердить новый адрес"
    if request.method == "GET":
        return render(request, "account_link.html", {"title": title, "checking": True})

    token = request.POST.get("token", "")
    user = None
    try:
        pk, purpose, nonce = signing.loads(
            token, salt="account-link", max_age=settings.PASSWORD_RESET_TIMEOUT
        )
    except signing.BadSignature:
        pass
    else:
        if purpose == kind:
            user = User.objects.select_for_update().filter(pk=pk).first()
            if user and not constant_time_compare(getattr(user, kind + "_nonce"), digest(kind, nonce)):
                user = None
    if user is None:
        return render(request, "account_link.html", {"title": "Ссылка недействительна"}, status=400)

    form = SetPasswordForm(user) if kind == "reset" else None
    if request.POST.get("action") != "check":
        if kind == "reset":
            form = SetPasswordForm(user, request.POST)
            if form.is_valid():
                user.reset_nonce = ""
                form.save()  # Django invalidates existing sessions when the password hash changes.
                AuditEvent.objects.create(
                    actor=user, subject=user, action="password_set"
                )
                messages.success(request, "Пароль обновлён. Войдите с новым паролем.")
                return redirect("login")
        else:
            user.email = user.pending_email
            user.pending_email = user.email_nonce = user.reset_nonce = ""
            try:
                with transaction.atomic():
                    user.save()
            except IntegrityError:
                return HttpResponseBadRequest("Адрес уже используется.")
            AuditEvent.objects.create(actor=user, subject=user, action="email_verified")
            messages.success(request, "Адрес обновлён.")
            return redirect("profile")
    return form_page(
        request,
        title,
        form,
        "Сохранить" if kind == "reset" else "Подтвердить",
        link_step=True,
        token=request.POST.get("token", ""),
    )

@manager_only
@never_cache
def employee_label(request, pk, image=False):
    person = get_object_or_404(User, pk=pk)
    if person.status == User.Status.DELETED and not request.user.is_superuser:
        return HttpResponseForbidden()
    if image:
        from inventory.labels import qr_svg

        return qr_svg("employee", person.us)
    return render(request, "employee_label.html", {"person": person})
