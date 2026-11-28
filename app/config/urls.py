from accounts import administration, views
from django.urls import include, path
from . import pwa, preferences, push

urlpatterns = [
    path("settings/push/", push.subscription_view, name="ui_push"),
    path("health/", preferences.health, name="ui_health"),
    path("guide/", preferences.guide, name="ui_guide"),
    path("settings/", preferences.settings_view, name="ui_settings"),
    path("settings/language/", preferences.language, name="ui_language"),
    path("settings/translations.js", preferences.translations, name="ui_translations"),
    path("manifest.webmanifest", pwa.manifest, name="app_manifest"),
    path("app-icon/<int:size>.png", pwa.icon, name="app_icon"),
    path("service-worker.js", pwa.worker, name="app_worker"),
    path("", views.profile, name="profile"),
    path("login/", views.sign_in, name="login"),
    path("logout/", views.sign_out, name="logout"),
    path("registration/", views.register, name="register"),
    path("registration/code/", views.verify, name="verify"),
    path("people/<int:pk>/avatar.jpg", views.avatar, name="avatar"),
    path("people/<int:pk>/label/", administration.employee_label, name="employee_label"),
    path("people/<int:pk>/label/qr.svg", administration.employee_label, {"image": True}, name="employee_qr"),
    path("profile/qr.svg", views.personal_qr, name="personal_qr"),
    path("profile/label/", views.personal_label, name="personal_label"),
    path("", include("inventory.urls")),
    path("q/employee/<str:us>/", views.external_employee, name="external_employee"),
    path("employees/<str:us>/", views.employee_status, name="employee_status"),
    path("q/us/<int:pk>/", views.external_us, name="external_us"),
    path("people/", administration.people, name="people"),
    path("people/<int:pk>/", administration.account, name="account"),
    path("confirm/<slug:kind>/", administration.link, name="link"),
]
