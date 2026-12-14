from django import forms

from photos import MAX_BYTES

from .addresses import PlaceChoice, PlaceTree
from .models import Category, Instance, Place
from .photos import prepare_photo


DUPLICATE_NUMBER = "Этот номер уже используется."


class CardForm(forms.ModelForm):
    extra_fields = ()
    photo_file = forms.FileField(
        label="Фотография", required=False,
        widget=forms.FileInput(attrs={
            "accept": "image/jpeg,image/png,image/webp", "data-limit": MAX_BYTES, "aria-describedby": "photo-limits",
        }),
    )
    remove_photo = forms.BooleanField(label="Удалить фотографию", required=False)

    def clean_photo_file(self):
        upload = self.cleaned_data["photo_file"]
        return prepare_photo(upload) if upload else None

    @property
    def primary_fields(self):
        return [field for field in self if field.name not in ("photo_file", "remove_photo", *self.extra_fields)]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk or not self.initial_photo_id:
            self.fields.pop("remove_photo", None)
        if self.instance.pk:
            del self.fields["number"]
            self.fields["version"] = forms.IntegerField(
                initial=self.instance.description_version, widget=forms.HiddenInput,
            )

    @property
    def initial_photo_id(self):
        return getattr(self.instance, "photo_id", None)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("photo_file") and cleaned.get("remove_photo"):
            raise forms.ValidationError("Выберите замену или удаление фотографии.")
        if self.data.keys() - self.fields.keys() - {"csrfmiddlewaretoken"}:
            raise forms.ValidationError("Форма содержит недоступные для изменения поля.")
        if self.instance.pk:
            for name in self.Meta.fields:
                if name != "number" and name not in self.data and not self.fields[name].required:
                    cleaned[name] = getattr(self.instance, name)
        return cleaned


class PlaceForm(CardForm):
    parent = PlaceChoice(
        label="Находится в", required=False, empty_label="Без родительского места",
        queryset=Place.objects.filter(inspection_desk=None).order_by("name", "number"),
        error_messages={"invalid_choice": "Выберите обычное место вне перемещаемой ветви."},
    )
    confirm_move = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, tree=None, **kwargs):
        super().__init__(*args, **kwargs)
        if "parent" not in self.fields:
            return
        field = self.fields["parent"]
        field.tree = tree or PlaceTree()
        if self.instance.pk:
            field.queryset = field.queryset.exclude(pk__in=list(field.tree.branch(self.instance.pk)))

    class Meta:
        model = Place
        fields = ("name", "number", "parent", "description")
        labels = {"name": "Название", "number": "Полный номер", "description": "Описание"}
        error_messages = {"number": {"unique": DUPLICATE_NUMBER}}
        help_texts = {"number": "Восемь цифр, включая начальные нули."}
        widgets = {
            "number": forms.TextInput(attrs={"inputmode": "numeric"}),
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class CategorySelect(forms.Select):
    children = ()

    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        if (getattr(value, "instance", None) and value.instance.parent_id) or str(value) in self.children:
            option["attrs"]["data-child"] = "true"
        return option


class InstanceForm(CardForm):
    category = forms.ModelChoiceField(
        label="Категория", queryset=Category.tree(), required=False, empty_label="Без категории",
        widget=CategorySelect, help_text=Instance._meta.get_field("category").help_text,
    )

    icon = forms.ChoiceField(
        label="Иконка предмета", choices=Instance.Icon.choices,
        initial=Instance.Icon.BOX, required=False, widget=forms.RadioSelect,
    )

    class Meta(PlaceForm.Meta):
        model = Instance
        fields = ("name", "number", "category", "icon", "description", *Instance.EXTRA_FIELDS)

    extra_fields = Instance.EXTRA_FIELDS

    @property
    def additional_fields(self):
        return [self[name] for name in Instance.EXTRA_FIELDS]

    @property
    def has_extra_values(self):
        return any(field.value() for field in self.additional_fields)

    def clean_icon(self):
        return self.cleaned_data["icon"] or Instance.Icon.BOX


class InspectionDeskForm(PlaceForm):
    parent = None
    confirm_move = None
    photo_file = None
    remove_photo = None

    class Meta(PlaceForm.Meta):
        fields = ("number",)


class InitialPlacementForm(forms.Form):
    place = PlaceChoice(
        queryset=Place.objects.filter(inspection_desk__isnull=True).order_by("name", "number"), label="Место",
    )
    key = forms.UUIDField(widget=forms.HiddenInput)


class CatalogSearchForm(forms.Form):
    category = forms.ChoiceField(required=False, label="Категория предмета", widget=CategorySelect)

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
    direct = forms.BooleanField(required=False, label="Только это место", widget=forms.CheckboxInput(attrs={"value": "1"}))
    place = PlaceChoice(
        required=False, to_field_name="number", label="Место", empty_label="Все места",
        queryset=Place.objects.order_by("name", "number"),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        groups = Category.tree()
        self.fields["category"].widget.children = {str(group.pk) for group in groups if group.parent_id}
        self.fields["category"].choices = [
            ("", "Все категории"), ("none", "Без категории"),
            *((str(group.pk), str(group)) for group in groups),
        ]
