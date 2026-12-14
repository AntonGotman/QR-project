from uuid import uuid4

from django import forms
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from accounts.access import administrator_required
from catalog.addresses import PlaceChoice
from catalog.models import Instance, Place

from .commands import MovementConflict
from .inspection import RESULT_POSITIONS, finish_inspection
from .models import MovementOperation


class InspectionForm(forms.Form):
    key = forms.UUIDField(widget=forms.HiddenInput)
    position_version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    outcome = forms.ChoiceField(
        label="Результат",
        choices=[("", "Выберите результат"), *((outcome.value, outcome.label) for outcome in RESULT_POSITIONS)],
    )
    place = PlaceChoice(
        label="Место назначения", required=False,
        queryset=Place.objects.filter(inspection_desk__isnull=True).order_by("name", "number"),
        help_text="Заполните при успешной проверке с назначением места.",
    )
    reason = forms.CharField(
        label="Причина", required=False, max_length=MovementOperation._meta.get_field("reason").max_length,
        help_text="Обязательна при неудовлетворительном результате.",
        widget=forms.Textarea(attrs={"rows": 3}),
    )


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def inspection_result(request, number):
    instance = get_object_or_404(Instance.objects.select_related("place"), number=number)
    if request.method != "POST" and instance.position != Instance.Position.UNDER_INSPECTION:
        return redirect("catalog_instance", number=number)

    form = InspectionForm(
        request.POST if request.method == "POST" else None,
        initial={"key": uuid4(), "position_version": instance.position_version},
    )
    status = 200
    if request.method == "POST":
        status = 400
        if form.is_valid():
            place = form.cleaned_data["place"]
            try:
                finish_inspection(
                    actor_id=request.user.pk, number=number, key=form.cleaned_data["key"],
                    position_version=form.cleaned_data["position_version"], outcome=form.cleaned_data["outcome"],
                    place_number=place.number if place else None, reason=form.cleaned_data["reason"],
                )
            except MovementConflict as error:
                form.add_error(None, str(error))
                status = 409
            else:
                return redirect("catalog_instance", number=number)
    return render(request, "movements/inspection_result.html", {
        "instance": instance, "form": form,
    }, status=status)
