from django.contrib.auth.views import LogoutView
from django.urls import path

from . import appeal_views, profile_views, views

urlpatterns = [
    path("", profile_views.home, name="home"),
    path("login/", profile_views.AccountLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("access/", views.access_status, name="access_status"),
    path("access/resend/", views.resend_email, name="resend_email"),
    path("access/verify/<str:token>/", views.verification, name="verify_email"),
    path("access/verified/", views.verified, name="email_verified"),
    path("profile/", profile_views.profile_page, name="profile"),
    path("profile/photo/", profile_views.change_photo, name="change_photo"),
    path("profile/edit/", profile_views.edit_profile, name="edit_profile"),
    path("profile/settings/", profile_views.preferences, name="preferences"),
    path("profile/settings/guide/", profile_views.user_guide, name="user_guide"),
    path("profile/email/", profile_views.request_email_change, name="request_email_change"),
    path("profile/email/confirm/<str:token>/", profile_views.confirm_email_change, name="confirm_email_change"),
    path("profile/password/", profile_views.edit_password, name="edit_password"),
    path("password/reset/confirm/", profile_views.set_password, name="set_password"),
    path("password/reset/<str:token>/", profile_views.open_password_reset, name="open_password_reset"),
    path("users/", profile_views.users, name="users"),
    path("users/<int:profile_id>/", profile_views.profile_page, name="user_profile"),
    path("users/<int:profile_id>/edit/", profile_views.edit_user, name="edit_user"),
    path("users/<int:profile_id>/email/", profile_views.request_email_change, name="admin_email_change"),
    path("users/<int:profile_id>/avatar/", profile_views.avatar, name="profile_avatar"),
    path("users/<int:profile_id>/label/", profile_views.profile_label, name="profile_label"),
    path("users/<int:profile_id>/password/send/", profile_views.send_password_reset, name="send_password_reset"),
    path("appeals/", appeal_views.appeals, name="appeals"),
    path("appeals/new/", appeal_views.create_appeal, name="create_appeal"),
    path("appeals/<int:appeal_id>/", appeal_views.appeal_detail, name="appeal_detail"),
    path("appeals/<int:appeal_id>/resolve/", appeal_views.resolve_appeal, name="resolve_appeal"),
    path("work/", views.work, name="work"),
    path("access/approvals/", views.requests_for_approval, name="approval_queue"),
    path("access/approvals/<int:profile_id>/approve/", views.approve, name="approve_employee"),
]
