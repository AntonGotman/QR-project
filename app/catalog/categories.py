from django import forms
from django.core.signing import Signer
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from accounts.access import administrator_required

from .models import Category
from .search import catalog_links


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "parent")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        parent = self.fields["parent"]
        parent.queryset = Category.objects.filter(parent=None).exclude(pk=self.instance.pk).order_by("name")
        parent.empty_label = "Верхний уровень"


@administrator_required
@require_http_methods(["GET", "HEAD", "POST"])
@transaction.atomic
def directory(request, pk=None):
    post = request.method == "POST"
    if post:
        # Serialize hierarchy changes before checking depth, counts and destination.
        list(Category.objects.select_for_update().order_by("pk").values_list("pk", flat=True))
    group = get_object_or_404(Category, pk=pk) if pk is not None else Category()
    old_parent = group.parent_id
    old_path = str(group)
    count = group.items.count() if pk else 0
    children = group.children.count() if pk else 0
    deleting = pk is not None and post and request.POST.get("action") == "delete"
    form = CategoryForm(request.POST if post and not deleting else None, instance=group)
    back = reverse("categories", query=request.GET)
    confirmation = ""
    if deleting:
        if not count and not children:
            group.delete()
            return redirect(back)
    elif form.is_valid():
        if pk and old_parent != group.parent_id:
            confirmation = Signer(salt="category-move").signature(
                str((pk, old_parent, old_path, group.parent_id, str(group), count))
            )
        if not confirmation or request.POST.get("confirm") == confirmation:
            try:
                with transaction.atomic():
                    form.save()
            except IntegrityError:
                form.add_error("name", "На этом уровне уже есть категория с таким названием.")
            else:
                return redirect(back)
    return render(request, "catalog/categories.html", {
        "form": form, "group": group, "old_path": old_path, "count": count, "children": children,
        "blocked": deleting, "confirmation": confirmation, "groups": Category.tree(), "back": back,
        **catalog_links(request.GET, administrator=True),
    })
