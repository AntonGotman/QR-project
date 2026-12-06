from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.contrib.auth.forms import AuthenticationForm, UsernameField, UserCreationForm

from .models import AccessProfile, Appeal


class LoginForm(AuthenticationForm):
    username = UsernameField(label="Логин", widget=forms.TextInput(attrs={"autocomplete": "username"}))


class RegistrationForm(UserCreationForm):
    display_name = forms.CharField(
        label="Имя и фамилия", max_length=160, required=False,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    email = forms.EmailField(label="Электронная почта", max_length=254)
    field_order = ["display_name", "email", "username", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.pop("autofocus", None)
        self.fields["username"].label = "Логин"
        self.fields["email"].widget.attrs["autocomplete"] = "email"
        self.fields["password2"].label = "Повторите пароль"

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if AccessProfile.objects.filter(email=email).exists():
            raise forms.ValidationError("Для этого адреса уже есть учётная запись.")
        return email


class EmailChangeForm(forms.Form):
    email = forms.EmailField(label="Новый адрес электронной почты", max_length=254)

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class ConfirmAccountForm(forms.Form):
    password = forms.CharField(label="Текущий пароль", widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))


class PhotoForm(forms.Form):
    avatar_file = forms.ImageField(label="Фото профиля", required=False)
    clear_avatar = forms.BooleanField(label="Удалить фото", required=False)

    def clean_avatar_file(self):
        photo = self.cleaned_data["avatar_file"]
        if photo and (photo.size > 4 * 1024 * 1024 or photo.image.width * photo.image.height > 16_000_000):
            raise forms.ValidationError("Выберите фото до 4 МБ и 16 Мп.")
        return photo


class ProfileForm(PhotoForm, forms.ModelForm):
    field_order = ["avatar_file", "clear_avatar", "display_name"]

    class Meta:
        model = AccessProfile
        fields = ["display_name"]
        labels = {"display_name": "Отображаемое имя"}


class AdminProfileForm(ProfileForm):
    username = forms.CharField(label="Логин", max_length=150, validators=[UnicodeUsernameValidator()])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["username"] = self.instance.user.get_username()

    def clean_username(self):
        username = self.cleaned_data["username"]
        if get_user_model().objects.filter(username=username).exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError("Этот логин уже используется.")
        return username


class AppealForm(forms.ModelForm):
    class Meta:
        model = Appeal
        fields = ["subject", "message"]
        labels = {"subject": "Тема", "message": "Сообщение"}
        widgets = {"message": forms.Textarea(attrs={"rows": 5})}
