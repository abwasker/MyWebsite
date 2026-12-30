from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError

from .forms import AdminLoginForm
from .models import Profile
from .signals import email_taken

admin.site.login_form = AdminLoginForm


class OneEmailUserChangeForm(UserChangeForm):
    def clean_email(self):
        email = self.cleaned_data["email"]
        if email_taken(email, self.instance):
            raise ValidationError("Another account already uses this email address.")
        return email


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False


admin.site.unregister(User)


@admin.register(User)
class SiteUserAdmin(UserAdmin):
    form = OneEmailUserChangeForm
    list_display = ("username", "public_name", "email", "is_staff", "last_login")

    def get_inlines(self, request, obj):
        # A new user's profile is created by the signal, so there is nothing to edit yet.
        return [ProfileInline] if obj else []

    @admin.display(description="Display name")
    def public_name(self, obj):
        profile = getattr(obj, "profile", None)
        return profile.display_name if profile else ""
