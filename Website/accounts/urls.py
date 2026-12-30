"""Invitations and registration, then Django's account pages with some replaced."""

from django.contrib.auth.views import LoginView
from django.urls import include, path
from django.views.generic import RedirectView

from . import account, views
from .forms import LoginForm

urlpatterns = [
    # These come first, so they win over the same names in Django's list below.
    path("login/", LoginView.as_view(authentication_form=LoginForm), name="login"),
    path("password_reset/", views.PasswordResetView.as_view(), name="password_reset"),
    path("password_reset/done/", views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", views.PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("me/", account.my_account, name="my-account"),
    path("me/delete/", account.delete_account, name="delete-account"),
    path("email/<token>/", account.confirm_email, name="confirm-email"),
    # Django's own page for this looks like its admin. My Account replaces it.
    path("password_change/", RedirectView.as_view(pattern_name="my-account"), name="password_change"),
    path("password_change/done/", RedirectView.as_view(pattern_name="my-account"), name="password_change_done"),
    path("invitations/", views.invitation_list, name="invitations"),
    path("invitations/<int:pk>/resend/", views.invitation_resend, name="invitation-resend"),
    path("invitations/<int:pk>/cancel/", views.invitation_cancel, name="invitation-cancel"),
    path("join/<token>/", views.join, name="join"),
    path("", include("django.contrib.auth.urls")),
]
