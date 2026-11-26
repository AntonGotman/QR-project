from datetime import date
from unicodedata import normalize

from django import forms
from django.contrib.auth.password_validation import validate_password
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
    position = forms.CharField(label="Должность", required=False, max_length=120)
    username = forms.CharField(
        label="Логин", max_length=150, validators=[UnicodeUsernameValidator()]
    )
    email = forms.EmailField(label="Электронная почта", max_length=254)

    def __init__(self, *args, subject=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.subject = subject
        if subject and subject.is_superuser and subject.birth_date is None:
            self.fields["birth_date"].required = False

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        if value and value > date.today():
            raise forms.ValidationError(
                "Дата рождения должна быть в прошлом или сегодня."
            )
        return value

    def clean(self):
        values = super().clean()
        others = (
            User.objects.exclude(pk=self.subject.pk)
            if self.subject
            else User.objects.all()
        )
        for field, label in (("username", "Логин"), ("email", "Адрес")):
            if field not in values:
                continue
            value = canonical(values[field])
            reserved = (
                field == "username"
                and value == "admin"
                and not (self.subject and self.subject.username == "admin")
            )
            if (
                len(value) > self.fields[field].max_length
                or reserved
                or others.filter(**{field: value}).exists()
            ):
                self.add_error(field, f"{label} недоступен.")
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

    def clean(self):
        values = super().clean()
        confirmation = values.get("password_confirmation")
        if confirmation and "password" in values and confirmation != values["password"]:
            self.add_error("password_confirmation", "Пароли различаются. Повторите первый пароль.")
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
