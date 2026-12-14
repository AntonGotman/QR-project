import re
from urllib.parse import urlencode

from django.db.models import F, Q
from django.urls import reverse

from .models import Instance, Place


FILTER_NAMES = ("q", "availability", "place", "category", "sort", "view")
SEARCH_ORIGIN = ("from_catalog", "1")
TERM_SEPARATOR = re.compile(r"[\s\-‐‑‒–—]+")


def filter_catalog(query, availability, place, sort, number="", category=""):
    ordering = {"number": ("number",), "number-desc": ("-number",), "name-desc": ("-name", "number")}.get(sort, ("name", "number"))
    instances = Instance.objects.select_related("category__parent", "place", "holder__access_profile").defer(
        "holder__access_profile__avatar",
    ).annotate(photo_id=F("photo__pk")).order_by(*ordering)
    places = Place.objects.annotate(photo_id=F("photo__pk")).order_by(*ordering)
    for term in filter(None, TERM_SEPARATOR.split(query)):
        matches = Q(name__icontains=term) | Q(number__contains=term)
        matches |= Q(description__icontains=term)
        places = places.filter(matches)
        matches |= Q(category__name__icontains=term) | Q(category__parent__name__icontains=term)
        for field in Instance.EXTRA_FIELDS:
            matches |= Q(**{f"{field}__icontains": term})
        instances = instances.filter(matches)
    if category:
        places = places.none()
        if category == "none":
            instances = instances.filter(category__isnull=True)
        else:
            instances = instances.filter(Q(category_id=category) | Q(category__parent_id=category))
    if place is not None:
        instances = instances.filter(place=place)
        places = places.filter(pk=place.pk)
    if availability == "available":
        instances = instances.filter(position__in=Instance.AVAILABLE_POSITIONS)
    elif availability == "unavailable":
        instances = instances.exclude(position__in=Instance.AVAILABLE_POSITIONS)
    if number:
        instances = instances.filter(number=number)
        places = places.filter(number=number)
    return instances, places


def catalog_links(parameters, administrator=False):
    names = (*FILTER_NAMES, "number") if administrator else FILTER_NAMES
    filters = [(name, parameters[name]) for name in names if parameters.get(name)]
    return {
        "catalog_url": reverse("catalog" if administrator else "employee_catalog", query=filters),
        "catalog_query": urlencode([SEARCH_ORIGIN, *filters]),
    }
