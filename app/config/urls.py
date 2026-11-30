from django.urls import include, path

urlpatterns = [
    path("", include("accounts.urls")),
    path("", include("scanning.urls")),
    path("", include("catalog.urls")),
    path("", include("movements.urls")),
]
