from django.urls import include, path, re_path

from . import administration, categories, photos, views
from .labels import ITEM, PLACE, PUBLIC_NUMBER

urlpatterns = [
    path("photos/<int:photo_id>/", photos.picture, name="card_photo"),
    path("photos/<int:photo_id>/thumb/", photos.picture, {"thumbnail": True}, name="card_thumbnail"),
    path("work/catalog/", views.employee_catalog, name="employee_catalog"),
    re_path(rf"^items/(?P<number>{PUBLIC_NUMBER})/$", views.instance_card, name="instance_card"),
    re_path(rf"^places/(?P<number>{PUBLIC_NUMBER})/$", views.place_register, name="place_register"),
    path("catalog/", administration.catalog, name="catalog"),
    path("catalog/categories/", categories.directory, name="categories"),
    path("catalog/categories/<int:pk>/", categories.directory, name="edit_category"),
    path("catalog/places/new/", administration.create_place, name="create_place"),
    re_path(rf"^catalog/items/(?P<number>{PUBLIC_NUMBER})/edit/$", administration.edit_instance, name="edit_instance"),
    re_path(rf"^catalog/places/(?P<number>{PUBLIC_NUMBER})/edit/$", administration.edit_place, name="edit_place"),
    path("inspection-desk/", administration.inspection_desk, name="inspection_desk"),
    path("catalog/inspection-desk/new/", administration.register_inspection_desk, name="register_inspection_desk"),
    path("catalog/items/new/", administration.create_instance, name="create_instance"),
    re_path(rf"^catalog/places/(?P<number>{PUBLIC_NUMBER})/$", administration.catalog_place, name="catalog_place"),
    re_path(rf"^catalog/items/(?P<number>{PUBLIC_NUMBER})/$", administration.catalog_instance, name="catalog_instance"),
    re_path(
        rf"^catalog/items/(?P<number>{PUBLIC_NUMBER})/place/$",
        administration.initial_placement, name="initial_placement",
    ),
    re_path(
        rf"^catalog/labels/(?P<kind>{ITEM}|{PLACE})/(?P<number>{PUBLIC_NUMBER})/",
        include([
            path("", administration.print_label, name="print_label"),
            path("qr.png", administration.label_png, name="label_png"),
            path("label.svg", administration.label_svg, name="label_svg"),
        ]),
    ),
]
