"""What the site keeps about an account beyond Django's own user record."""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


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


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


class InvitationQuerySet(models.QuerySet):
    def pending(self):
        """Not used yet. Includes expired ones, which can be sent again."""
        return self.filter(accepted_at=None)

    def usable(self, token):
        return self.pending().filter(token_hash=_hash(token), expires_at__gt=timezone.now())


class Invitation(models.Model):
    """An invitation to register. The link in the email holds a secret token.

    Only the token's hash is stored, so nobody reading the database can use a
    link meant for someone else. That also means a link cannot be shown again:
    sending again makes a new one and ends the old one.
    """

    GOOD_FOR = timedelta(days=7)

    email = models.EmailField(max_length=254)
    note = models.CharField(max_length=300, blank=True)
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    sent_at = models.DateTimeField(null=True)  # NULL when the email could not be sent
    accepted_at = models.DateTimeField(null=True)
    # The account it became. Deleting the account deletes this too, and its email address.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True,
                                related_name="invitation")

    objects = InvitationQuerySet.as_manager()

    def __str__(self):
        return f"Invitation {self.pk}"

    @property
    def expired(self):
        return self.expires_at <= timezone.now()

    def renew(self):
        """Save with a fresh link and expiry. Returns the token: the only time it is known."""
        token = secrets.token_urlsafe(32)
        self.token_hash = _hash(token)
        self.expires_at = timezone.now() + self.GOOD_FOR
        self.sent_at = None
        self.save()
        return token
