from django import forms

from .models import Instance, Place


class PlaceForm(forms.ModelForm):
    class Meta:
        model = Place
        fields = ("name", "number")
        labels = {"name": "Название", "number": "Полный номер"}
        help_texts = {"number": "Восемь цифр, включая начальные нули."}
        widgets = {"number": forms.TextInput(attrs={"inputmode": "numeric"})}


class InstanceForm(forms.ModelForm):
    class Meta(PlaceForm.Meta):
        model = Instance


class InspectionDeskForm(PlaceForm):
    class Meta(PlaceForm.Meta):
        fields = ("number",)


class InitialPlacementForm(forms.Form):
    place = forms.ModelChoiceField(
        queryset=Place.objects.filter(inspection_desk__isnull=True).order_by("name", "number"), label="Место",
    )
    key = forms.UUIDField(widget=forms.HiddenInput)
