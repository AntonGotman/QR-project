from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import AccessProfile


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(label="Электронная почта", max_length=254)
    field_order = ["username", "email", "password1", "password2"]

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if AccessProfile.objects.filter(email=email).exists():
            raise forms.ValidationError("Для этого адреса уже есть учётная запись.")
        return email
