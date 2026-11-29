from django.urls import path, re_path

from catalog.labels import PUBLIC_NUMBER

from . import views

urlpatterns = [
    re_path(rf"^items/(?P<number>{PUBLIC_NUMBER})/take/$", views.take, name="take_instance"),
    path("my-items/", views.my_items, name="my_items"),
]
