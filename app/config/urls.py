from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("sw.js", TemplateView.as_view(template_name="interface/sw.js", content_type="application/javascript")),
    path("", include("accounts.urls")),
    path("", include("scanning.urls")),
    path("", include("catalog.urls")),
    path("", include("movements.urls")),
]
