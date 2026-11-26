from io import BytesIO

from django import forms
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import Category, Item, Place, PlaceType
from .services import category_ids


class PhotoForm(forms.ModelForm):
    picture = forms.FileField(
        label="Фотография", required=False, help_text="JPEG, PNG или WebP, до 5 МБ."
    )
    remove_photo = forms.BooleanField(label="Убрать фотографию", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.photo:
            self.fields.pop("remove_photo")

    def clean_picture(self):
        file = self.cleaned_data.get("picture")
        if not file:
            return None
        if file.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Максимальный размер файла — 5 МБ.")
        try:
            with Image.open(file, formats=["JPEG", "PNG", "WEBP"]) as image:
                if image.width * image.height > 16_000_000:
                    raise forms.ValidationError("Разрешение фотографии слишком велико.")
                image.thumbnail((1024, 1024))
                clean = ImageOps.exif_transpose(image).convert("RGB")
                result = BytesIO()
                clean.save(result, format="JPEG", quality=85)
                return result.getvalue()
        except (
            UnidentifiedImageError,
            OSError,
            ValueError,
            Image.DecompressionBombError,
        ):
            raise forms.ValidationError("Не удалось прочитать фотографию.")


class PlaceForm(PhotoForm):
    type_name = forms.CharField(
        label="Тип места", max_length=80, help_text="Например, стол или стеллаж."
    )

    class Meta:
        model = Place
        fields = ["name", "type_name", "is_zone", "description"]
        labels = {"is_zone": "Админ-зона"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["type_name"].initial = self.instance.kind.name
            self.fields["is_zone"].disabled = True


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "parent"]

    def clean_parent(self):
        parent = self.cleaned_data.get("parent")
        if (
            self.instance.pk
            and parent
            and parent.pk in category_ids(self.instance.pk, True)
        ):
            raise forms.ValidationError(
                "Категория не может быть вложена в саму себя или своего потомка."
            )
        return parent


class PlacementFields(forms.Form):
    mode = forms.ChoiceField(
        label="Размещение",
        choices=[
            ("any", "Любое обычное место"),
            ("selected", "Выбранные типы или места"),
        ],
    )
    types = forms.ModelMultipleChoiceField(
        label="Разрешённые типы",
        queryset=PlaceType.objects.order_by("name"),
        required=False,
    )
    places = forms.ModelMultipleChoiceField(
        label="Конкретные места",
        queryset=Place.objects.filter(is_zone=False).defer("photo").order_by("name"),
        required=False,
    )

    def clean(self):
        data = super().clean()
        if (
            data.get("mode") == "selected"
            and not data.get("types")
            and not data.get("places")
        ):
            raise forms.ValidationError("Выберите хотя бы один тип или одно место.")
        return data

    def rules(self):
        unrestricted = self.cleaned_data["mode"] == "any"
        return {
            "any": unrestricted,
            "types": []
            if unrestricted
            else sorted(p.pk for p in self.cleaned_data["types"]),
            "places": []
            if unrestricted
            else sorted(p.pk for p in self.cleaned_data["places"]),
        }


class BulkRulesForm(PlacementFields):
    category = forms.ModelChoiceField(
        label="Категория", queryset=Category.objects.order_by("name")
    )
    descend = forms.BooleanField(label="Включить вложенные категории", required=False)
    field_order = ["category", "descend", "mode", "types", "places"]


class ItemForm(PlacementFields, PhotoForm):
    revision = forms.IntegerField(widget=forms.HiddenInput, initial=0)

    class Meta:
        model = Item
        fields = ["name", "kind", "category", "description"]

    field_order = [
        "name",
        "kind",
        "category",
        "description",
        "picture",
        "remove_photo",
        "mode",
        "types",
        "places",
        "revision",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        obj = self.instance
        if obj.pk:
            self.initial.update(
                mode="any" if obj.unrestricted else "selected",
                types=list(obj.allowed_types.values_list("pk", flat=True)),
                places=list(obj.allowed_places.values_list("pk", flat=True)),
                revision=obj.catalog_revision,
            )

    def clean_revision(self):
        revision = self.cleaned_data["revision"]
        if self.instance.pk and revision != self.instance.catalog_revision:
            raise forms.ValidationError("Карточка изменилась. Откройте её заново.")
        return revision
