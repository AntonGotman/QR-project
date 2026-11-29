from django.urls import re_path

from . import views
from .labels import PUBLIC_NUMBER

urlpatterns = [
    re_path(rf"^items/(?P<number>{PUBLIC_NUMBER})/$", views.instance_card, name="instance_card"),
    re_path(rf"^places/(?P<number>{PUBLIC_NUMBER})/$", views.place_register, name="place_register"),
]
