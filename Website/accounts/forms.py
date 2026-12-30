from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from . import limits


class LimitedLogin:
    """Limits wrong passwords. Shared by the site's login and Django admin's."""

    def clean(self):
        username = self.cleaned_data.get("username")
        if not (username and self.cleaned_data.get("password")):
            return super().clean()

        account = limits.login_parts(self.request, username)
        by_visitor = limits.hit(limits.LOGIN_PER_VISITOR, "login", limits.visitor(self.request))
        by_account = by_visitor and limits.hit(limits.LOGIN_PER_ACCOUNT_AND_VISITOR, *account)
        if not by_account:
            if by_visitor:
                by_visitor.delete()  # the password was never tried
            raise ValidationError("Too many tries. Please wait 15 minutes, or reset your password.", code="limited")

        cleaned = super().clean()  # raises when the password is wrong, leaving the attempts counted
        by_visitor.delete()
        limits.clear(*account)
        return cleaned


class LoginForm(LimitedLogin, AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Your username and password did not match. Please try again.",
    }


class AdminLoginForm(LimitedLogin, AdminAuthenticationForm):
    pass
