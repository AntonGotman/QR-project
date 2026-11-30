from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path
from django.views.generic import RedirectView

from . import views

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="access_status"), name="home"),
    path("login/", LoginView.as_view(redirect_authenticated_user=True), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("access/", views.access_status, name="access_status"),
    path("access/resend/", views.resend_email, name="resend_email"),
    path("access/verify/<str:token>/", views.verification, name="verify_email"),
    path("access/verified/", views.verified, name="email_verified"),
    path("work/", views.work, name="work"),
    path("access/approvals/", views.requests_for_approval, name="approval_queue"),
    path("access/approvals/<int:profile_id>/approve/", views.approve, name="approve_employee"),
]
