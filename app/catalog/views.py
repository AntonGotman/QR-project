import re

from django.db.models import F, Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from accounts.access import can_take_instance, employee_required
from movements.models import MovementEvent
from movements.scan import take_key_for

from .addresses import PlaceTree
from .forms import CatalogSearchForm
from .labels import PUBLIC_NUMBER
from .models import Instance, Place
from .search import SEARCH_ORIGIN, catalog_links, filter_catalog


@employee_required
@require_safe
@never_cache
def employee_catalog(request):
    return render_catalog(request)


def render_catalog(request, *, administrator=False):
    parameters = request.GET.copy()
    # Keep old administrator bookmarks visible in the unified search field.
    if administrator and parameters.get("number") and not parameters.get("q"):
        parameters["q"] = parameters["number"]
    form = CatalogSearchForm(parameters)
    if form.is_valid():
        instances, places = filter_catalog(
            form.cleaned_data["q"], form.cleaned_data["availability"], form.cleaned_data["place"],
            form.cleaned_data["sort"], category=form.cleaned_data["category"],
            tree=form.fields["place"].tree, direct=form.cleaned_data["direct"],
        )
    else:
        instances, places = Instance.objects.none(), Place.objects.none()
    return render(request, "catalog/workspace_catalog.html", {
        "form": form, "instances": instances, "places": places,
        "has_records": Instance.objects.exists() or Place.objects.exists(),
        "grid_view": form.is_valid() and form.cleaned_data["view"] == "grid",
        "administrator": administrator,
        "instance_route": "catalog_instance" if administrator else "instance_card",
        "place_route": "catalog_place" if administrator else "place_register",
        "catalog_route": "catalog" if administrator else "employee_catalog",
        "desk_registered": administrator and Place.objects.filter(inspection_desk=True).exists(),
        **catalog_links(parameters, administrator),
    })


def search_navigation(request, administrator):
    key, value = SEARCH_ORIGIN
    if request.GET.get(key) == value:
        return catalog_links(request.GET, administrator)
    return {}


@employee_required
@require_safe
def instance_card(request, number):
    return render_instance_card(request, number)


def render_instance_card(request, number, *, error=None, status=200, administrator=False):
    records = Instance.objects.select_related("category__parent", "place", "holder").annotate(
        photo_id=F("photo__pk"), place_photo_id=F("place__photo__pk"),
    )
    instance = get_object_or_404(records, number=number)
    if instance.place_id:
        PlaceTree().show_addresses([instance])
    may_take = instance.is_available and can_take_instance(request.user)
    navigation = search_navigation(request, administrator)
    history = MovementEvent.objects.filter(operation__instance=instance).select_related(
        "operation__actor", "from_place", "operation__to_place", "previous_holder",
    )
    return render(
        request, "catalog/instance_card.html",
        {
            "extra_details": [
                (instance._meta.get_field(field).verbose_name, getattr(instance, field))
                for field in Instance.EXTRA_FIELDS if getattr(instance, field)
            ],
            "edits": instance.edits.select_related("actor") if administrator else None,
            "instance": instance, "history": history, "error": error, "may_take": may_take,
            "take_key": take_key_for(request.session, instance) if may_take and not navigation else None,
            "administrator": administrator,
            "place_route": "catalog_place" if administrator else "place_register",
            "layout": "base.html" if administrator else "catalog/employee_layout.html",
            **navigation,
        },
        status=status,
    )


@employee_required
@require_safe
def place_register(request, number):
    return render_place_register(request, number)


def render_place_register(request, number, *, administrator=False):
    place = get_object_or_404(Place.objects.annotate(photo_id=F("photo__pk")), number=number)
    tree = PlaceTree()
    place.address = tree.paths[place.pk]
    children = [tree.places[pk] for pk in tree.children[place.pk]]
    descendants = request.GET.get("contents") == "all"
    ids = tree.scope(place.pk, direct=not descendants)
    instances = Instance.objects.filter(place_id__in=ids).select_related(
        "category__parent", "place", "holder__access_profile",
    ).defer("holder__access_profile__avatar").annotate(photo_id=F("photo__pk")).order_by("number")
    tree.show_addresses(instances)
    query = request.GET.copy()
    query.pop("contents", None)
    from_item = request.GET.get("from_item", "")
    history = None
    if administrator:
        history = MovementEvent.objects.filter(
            Q(from_place=place) | Q(operation__to_place=place),
        ).select_related("operation__actor", "operation__instance", "previous_holder")
    return render(request, "catalog/place_register.html", {
        "history": history,
        "edits": place.edits.select_related("actor") if administrator else None,
        "parent": tree.places.get(place.parent_id), "children": children,
        "descendants": descendants, "contents_query": query.urlencode(),
        "place_route": "catalog_place" if administrator else "place_register",
        "place": place, "instances": instances, "administrator": administrator,
        "from_item": from_item if re.fullmatch(PUBLIC_NUMBER, from_item) else None,
        "instance_route": "catalog_instance" if administrator else "instance_card",
        "layout": "base.html" if administrator else "catalog/employee_layout.html",
        **search_navigation(request, administrator),
    })
