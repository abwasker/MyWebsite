from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm
from django.contrib.auth.forms import AuthenticationForm, SetPasswordForm, UserCreationForm
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

from . import limits
from .models import Invitation, Profile, normalize_email
from .signals import email_taken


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


class DisplayNameForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ("display_name",)
        help_texts = {"display_name": "Shown beside your comments."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["display_name"].required = True


class AsksCurrentPassword(forms.Form):
    """Asks for the current password, so an unattended browser is not enough. Needs self.user."""

    current_password = forms.CharField(
        label="Current password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def clean_current_password(self):
        parts = ("confirm", self.user.pk)
        if not limits.hit(limits.CONFIRM_PASSWORD, *parts):
            raise ValidationError("Too many tries. Please wait 15 minutes.", code="limited")
        password = self.cleaned_data["current_password"]
        if not self.user.check_password(password):
            raise ValidationError("That isn't your current password.")
        limits.clear(*parts)
        return password


class ConfirmPasswordForm(AsksCurrentPassword):
    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)


class ChangeEmailForm(ConfirmPasswordForm):
    new_email = forms.EmailField(label="New email address", max_length=254,
                                 widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    field_order = ["new_email", "current_password"]

    def clean_new_email(self):
        email = normalize_email(self.cleaned_data["new_email"])
        if email == normalize_email(self.user.email):
            raise ValidationError("That is already your email address.")
        if email_taken(email, self.user):
            raise ValidationError("Another account already uses this email address.")
        return email


class ChangePasswordForm(SetPasswordForm, AsksCurrentPassword):
    field_order = ["current_password", "new_password1", "new_password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password2"].label = "New password again"
        self.fields["new_password2"].help_text = ""


class InviteForm(forms.ModelForm):
    class Meta:
        model = Invitation
        fields = ("email", "note")
        labels = {"email": "Their email address", "note": "A personal note (optional)"}
        widgets = {
            "email": forms.EmailInput(attrs={"autocomplete": "off"}),
            "note": forms.Textarea(attrs={"rows": 3}),
        }

    def clean_email(self):
        email = normalize_email(self.cleaned_data["email"])
        if email_taken(email):
            raise ValidationError("Someone with this address already has an account.")
        if Invitation.objects.pending().filter(email=email).exists():
            raise ValidationError("This address already has an invitation. You can send it again below.")
        return email


class JoinForm(UserCreationForm):
    # Plain letters only: MySQL treats "ann" and "\u00e1nn" as the same username.
    username = forms.CharField(
        min_length=3, max_length=30,
        validators=[RegexValidator(r"^[A-Za-z0-9._-]+\Z", "Use only letters, numbers, dots, dashes and underscores.")],
        help_text="You log in with this. Letters, numbers, dots, dashes and underscores. It can't be changed later.",
        widget=forms.TextInput(attrs={"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}),
    )
    display_name = forms.CharField(
        max_length=50, help_text="Shown beside your comments. You don't have to use your full name.",
        widget=forms.TextInput(attrs={"autocomplete": "nickname"}),
    )
    field_order = ["username", "display_name", "password1", "password2"]

    def __init__(self, *args, email, **kwargs):
        super().__init__(*args, **kwargs)
        # From the invitation, never from the visitor. Set first, so that the
        # password check can refuse one that resembles the address.
        self.instance.email = email
        self.fields["password2"].label = "Password again"
        self.fields["password2"].help_text = ""
