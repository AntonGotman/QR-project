from accounts import administration, views
from django.urls import path

urlpatterns = [
    path("", views.profile, name="profile"),
    path("login/", views.sign_in, name="login"),
    path("logout/", views.sign_out, name="logout"),
    path("registration/", views.register, name="register"),
    path("registration/code/", views.verify, name="verify"),
    path("profile/qr.svg", views.personal_qr, name="personal_qr"),
    path("workspace/", views.workspace, name="workspace"),
    path("q/us/<int:pk>/", views.external_us, name="external_us"),
    path("scanner/", views.scanner, name="scanner"),
    path("people/", administration.people, name="people"),
    path("people/<int:pk>/", administration.account, name="account"),
    path("confirm/<slug:kind>/", administration.link, name="link"),
]
