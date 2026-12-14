import re
from urllib.parse import urlencode

from django.db.models import Q
from django.urls import reverse

from .models import Instance, Place


FILTER_NAMES = ("q", "availability", "place")
SEARCH_ORIGIN = ("from_catalog", "1")
TERM_SEPARATOR = re.compile(r"[\s\-‐‑‒–—]+")


def filter_catalog(query, availability, place):
    instances = Instance.objects.select_related("place", "holder").order_by("name", "number")
    places = Place.objects.order_by("name", "number")
    for term in filter(None, TERM_SEPARATOR.split(query)):
        matches = Q(name__icontains=term) | Q(number__contains=term)
        instances = instances.filter(matches)
        places = places.filter(matches)
    if place is not None:
        instances = instances.filter(place=place)
        places = places.filter(pk=place.pk)
    if availability == "available":
        instances = instances.filter(position__in=Instance.AVAILABLE_POSITIONS)
    elif availability == "unavailable":
        instances = instances.exclude(position__in=Instance.AVAILABLE_POSITIONS)
    return instances, places


def catalog_links(parameters):
    filters = [(name, parameters[name]) for name in FILTER_NAMES if parameters.get(name)]
    return {
        "catalog_url": reverse("employee_catalog", query=filters),
        "catalog_query": urlencode([SEARCH_ORIGIN, *filters]),
    }
