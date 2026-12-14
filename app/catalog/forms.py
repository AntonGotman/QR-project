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
    icon = forms.ChoiceField(label="Иконка предмета", choices=Instance.Icon.choices, initial=Instance.Icon.BOX, required=False, widget=forms.RadioSelect)

    class Meta(PlaceForm.Meta):
        model = Instance
        fields = ("name", "number", "description", "icon")
        labels = {**PlaceForm.Meta.labels, "description": "Описание"}

    def clean_icon(self):
        return self.cleaned_data["icon"] or Instance.Icon.BOX


class InspectionDeskForm(PlaceForm):
    class Meta(PlaceForm.Meta):
        fields = ("number",)


class InitialPlacementForm(forms.Form):
    place = forms.ModelChoiceField(
        queryset=Place.objects.filter(inspection_desk__isnull=True).order_by("name", "number"), label="Место",
    )
    key = forms.UUIDField(widget=forms.HiddenInput)


class CatalogSearchForm(forms.Form):
    view = forms.ChoiceField(required=False, choices=(("list", "Список"), ("grid", "Сетка")))
    sort = forms.ChoiceField(required=False, label="Сортировка", choices=(
        ("", "По умолчанию"), ("name", "Название: А–Я"), ("name-desc", "Название: Я–А"),
        ("number", "Номер: по возрастанию"), ("number-desc", "Номер: по убыванию"),
    ))
    q = forms.CharField(
        required=False, max_length=200, label="Найти инструмент или место",
        widget=forms.TextInput(attrs={
            "type": "search", "placeholder": "Введите название, описание или ID", "autocomplete": "off",
        }),
    )
    availability = forms.ChoiceField(
        required=False, label="Доступность",
        choices=(("", "Любая"), ("available", "Только доступные"), ("unavailable", "Только недоступные")),
    )
    place = forms.ModelChoiceField(
        required=False, to_field_name="number", label="Место", empty_label="Все места",
        queryset=Place.objects.order_by("name", "number"),
    )
