"""One snapshot of the place hierarchy per screen, without per-row lookups."""

from collections import defaultdict

from django import forms
from django.core.signing import Signer
from django.utils.functional import cached_property

from .models import Instance, Place


class PlaceTree:
    def __init__(self, *, lock=False):
        places = Place.objects.only("id", "parent_id", "name", "number", "inspection_desk").order_by("pk")
        if lock:
            places = places.select_for_update()
        self.places = {place.pk: place for place in places}
        self.children = defaultdict(list)
        for place in self.places.values():
            self.children[place.parent_id].append(place.pk)
        self.paths = {}
        for pk in self.branch(None):
            place = self.places[pk]
            self.paths[pk] = self.path(place.parent_id, place.name)

    def branch(self, pk):
        pending = [pk] if pk else self.children[None].copy()
        while pending:
            current = pending.pop()
            yield current
            pending.extend(self.children[current])

    def scope(self, pk, *, direct):
        return [pk] if direct else list(self.branch(pk))

    def path(self, parent_id, name):
        return f"{self.paths[parent_id]} → {name}" if parent_id else name

    def label(self, place):
        return f"{self.paths[place.pk]} · {place.number}"

    def show_addresses(self, instances):
        for item in instances:
            if item.place_id:
                item.place.address = self.paths[item.place_id]

    def move_preview(self, place):
        branch = list(self.branch(place.pk))
        count = Instance.objects.filter(place_id__in=branch).count()
        before = self.paths[place.pk]
        after = self.path(place.parent_id, place.name)
        signature = Signer(salt="place-move").signature(str((
            place.pk, place.description_version, place.parent_id, before, after, branch, count,
        )))
        return {"before": before, "after": after, "nested": len(branch) - 1, "items": count, "signature": signature}


class PlaceChoice(forms.ModelChoiceField):
    def __init__(self, **kwargs):
        super().__init__(widget=forms.Select(attrs={"data-place": ""}), **kwargs)

    @cached_property
    def tree(self):
        return PlaceTree()

    def label_from_instance(self, obj):
        return self.tree.label(obj)
