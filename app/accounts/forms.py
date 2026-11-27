import re
from datetime import date
from unicodedata import normalize

from django import forms
from django.utils import timezone
from django.contrib.auth.password_validation import MinimumLengthValidator, get_default_password_validators, validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator

from .models import User


def canonical(value):
    return normalize("NFKC", value.strip()).casefold()


class ProfileForm(forms.Form):
    full_name = forms.CharField(label="ФИО", max_length=150)
    birth_date = forms.DateField(
        label="Дата рождения",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    position = forms.CharField(label="Должность (необязательно)", required=False, max_length=120)
    username = forms.CharField(
        label="Логин", max_length=150, validators=[UnicodeUsernameValidator()]
    )
    email = forms.EmailField(
        label="Электронная почта", max_length=254,
        error_messages={"invalid": "Введите адрес в формате name@example.com."},
    )

    def __init__(self, *args, subject=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.subject = subject
        if subject and subject.is_superuser and subject.birth_date is None:
            self.fields["birth_date"].required = False

    def clean_full_name(self):
        name = self.cleaned_data["full_name"]
        if self.subject and name == self.subject.full_name:
            return name
        letters = "А-Яа-яЁёA-Za-z"
        if not re.fullmatch(rf"[{letters}]+(?:[ ’'-][{letters}]+)*", name):
            raise forms.ValidationError("Введите ФИО буквами; допустимы пробел, дефис и апостроф.", code="invalid_name")
        return name

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        if self.subject and value == self.subject.birth_date:
            return value
        if value and not date(1900, 1, 1) <= value <= timezone.localdate():
            raise forms.ValidationError(
                "Укажите дату с 01.01.1900 по сегодняшний день включительно."
            )
        return value

    def clean(self):
        values = super().clean()
        others = (
            User.objects.exclude(pk=self.subject.pk)
            if self.subject
            else User.objects.all()
        )
        for field in ("username", "email"):
            if field not in values:
                continue
            value = canonical(values[field])
            reserved = (
                field == "username"
                and value == "admin"
                and not (self.subject and self.subject.username == "admin")
            )
            unchanged = self.subject and value == getattr(self.subject, field)
            if len(value) > self.fields[field].max_length:
                self.add_error(field, "Значение слишком длинное.")
            elif field == "username" and len(value) < 4 and not unchanged:
                self.add_error(field, forms.ValidationError("Не менее 4 символов.", code="username_too_short"))
            elif reserved or others.filter(**{field: value}).exists():
                message = "Логин недоступен." if field == "username" else "Адрес электронной почты занят."
                self.add_error(field, message)
            else:
                values[field] = value
        return values


class RegistrationForm(ProfileForm):
    password = forms.CharField(
        label="Пароль",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    password_confirmation = forms.CharField(
        label="Повторите пароль",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for validator in get_default_password_validators():
            if isinstance(validator, MinimumLengthValidator):
                self.fields["password"].widget.attrs["data-min-length"] = validator.min_length
                self.fields["password"].help_text = f"Не менее {validator.min_length} символов. Не используйте только цифры, распространённые пароли или личные данные."

    def clean(self):
        values = super().clean()
        confirmation = values.get("password_confirmation")
        if confirmation and "password" in values and confirmation != values["password"]:
            self.add_error("password_confirmation", forms.ValidationError("Пароли различаются. Повторите первый пароль.", code="password_mismatch"))
        if "password" in values:
            try:
                validate_password(
                    values["password"],
                    User(
                        username=values.get("username", ""),
                        email=values.get("email", ""),
                    ),
                )
            except forms.ValidationError as exc:
                self.add_error("password", exc)
        return values


class LoginForm(forms.Form):
    username = forms.CharField(
        label="Логин",
        max_length=150,
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )
    password = forms.CharField(
        label="Пароль",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )


class CodeForm(forms.Form):
    code = forms.RegexField(
        label="Код из письма",
        regex=r"^[0-9]{6}$",
        max_length=6,
        widget=forms.TextInput(
            attrs={"inputmode": "numeric", "autocomplete": "one-time-code"}
        ),
    )


class AvatarForm(forms.Form):
    picture = forms.FileField(label="Фото профиля", help_text="JPEG, PNG или WebP, до 5 МБ.",
                              widget=forms.FileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}))

    def clean_picture(self):
        from config.images import jpeg_image

        return jpeg_image(self.cleaned_data["picture"])
