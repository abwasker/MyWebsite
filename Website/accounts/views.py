from django.contrib.auth import views as auth_views

from . import limits
from .models import normalize_email


class PasswordResetView(auth_views.PasswordResetView):
    """Limits requests, so nobody can fill an inbox or use up Gmail's daily quota.

    Both limits apply whether or not the address has an account, so being
    refused says nothing about who has one.
    """

    def form_valid(self, form):
        by_visitor = limits.hit(limits.RESET_PER_VISITOR, "reset-visitor", limits.visitor(self.request))
        by_email = by_visitor and limits.hit(
            limits.RESET_PER_EMAIL, "reset-email", normalize_email(form.cleaned_data["email"]))
        if not by_email:
            form.add_error("email", "Too many reset requests. Please wait an hour and try again.")
            return self.form_invalid(form)
        return super().form_valid(form)


class PasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    def form_valid(self, form):
        response = super().form_valid(form)
        # Someone locked out by wrong guesses can log in with the new password now.
        limits.clear(*limits.login_parts(self.request, self.user.get_username()))
        return response
