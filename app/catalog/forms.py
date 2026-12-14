from django import forms

from .models import Instance, Place


DUPLICATE_NUMBER = "Этот номер уже используется."


class CardForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            del self.fields["number"]
            self.fields["version"] = forms.IntegerField(
                initial=self.instance.description_version, widget=forms.HiddenInput,
            )

    def clean(self):
        cleaned = super().clean()
        if self.data.keys() - self.fields.keys() - {"csrfmiddlewaretoken"}:
            raise forms.ValidationError("Форма содержит недоступные для изменения поля.")
        if self.instance.pk:
            for name in self.Meta.fields:
                if name != "number" and name not in self.data and not self.fields[name].required:
                    cleaned[name] = self.initial[name]
        return cleaned


class PlaceForm(CardForm):
    class Meta:
        model = Place
        fields = ("name", "number", "description")
        labels = {"name": "Название", "number": "Полный номер", "description": "Описание"}
        error_messages = {"number": {"unique": DUPLICATE_NUMBER}}
        help_texts = {"number": "Восемь цифр, включая начальные нули."}
        widgets = {
            "number": forms.TextInput(attrs={"inputmode": "numeric"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class InstanceForm(CardForm):
    icon = forms.ChoiceField(
        label="Иконка предмета", choices=Instance.Icon.choices,
        initial=Instance.Icon.BOX, required=False, widget=forms.RadioSelect,
    )

    class Meta(PlaceForm.Meta):
        model = Instance
        fields = ("name", "number", "icon", "description", *Instance.EXTRA_FIELDS)

    @property
    def primary_fields(self):
        return [field for field in self if field.name not in Instance.EXTRA_FIELDS]

    @property
    def additional_fields(self):
        return [self[name] for name in Instance.EXTRA_FIELDS]

    @property
    def has_extra_values(self):
        return any(field.value() for field in self.additional_fields)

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
