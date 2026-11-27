from accounts import administration, views
from django.urls import include, path

urlpatterns = [
    path("", views.profile, name="profile"),
    path("login/", views.sign_in, name="login"),
    path("logout/", views.sign_out, name="logout"),
    path("registration/", views.register, name="register"),
    path("registration/code/", views.verify, name="verify"),
    path("people/<int:pk>/avatar.jpg", views.avatar, name="avatar"),
    path("people/<int:pk>/label/", administration.employee_label, name="employee_label"),
    path("people/<int:pk>/label/qr.svg", administration.employee_label, {"image": True}, name="employee_qr"),
    path("profile/qr.svg", views.personal_qr, name="personal_qr"),
    path("", include("inventory.urls")),
    path("q/us/<int:pk>/", views.external_us, name="external_us"),
    path("people/", administration.people, name="people"),
    path("people/<int:pk>/", administration.account, name="account"),
    path("confirm/<slug:kind>/", administration.link, name="link"),
]
