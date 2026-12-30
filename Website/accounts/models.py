"""What the site keeps about an account beyond Django's own user record."""

from django.conf import settings
from django.db import models


def normalize_email(email):
    """The form used to compare addresses. None when there isn't one."""
    return (email or "").strip().lower() or None


class Profile(models.Model):
    """One per user, created automatically (signals.py)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(
        max_length=50, blank=True,
        help_text="Shown publicly beside comments. Blank shows “Member”; the login username is never shown.",
    )
    # Django's own email column allows duplicates. This copy, kept in step by
    # signals.py, is what lets the DATABASE refuse a second account per address.
    # NULL when there is no address, because any number of rows may be NULL.
    email = models.EmailField(max_length=254, unique=True, null=True, editable=False)

    def __str__(self):
        return self.public_name

    def save(self, *args, **kwargs):
        # Always the user's current address: the admin page holds a copy of this
        # row from before the user was saved, and would write the old one back.
        self.email = normalize_email(self.user.email)
        super().save(*args, **kwargs)

    @property
    def public_name(self):
        return self.display_name or "Member"


class Attempt(models.Model):
    """One counted action, for the limits in limits.py. Old rows delete themselves."""

    # A keyed hash of what is being limited, so no IP address or username is stored.
    key = models.CharField(max_length=64)
    created_at = models.DateTimeField(db_index=True)

    class Meta:
        indexes = [models.Index(fields=["key", "created_at"])]
