"""Changing an account's email address, once its owner proves they hold the new one."""

import logging

from django.contrib.auth import get_user_model
from django.core import signing
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.crypto import salted_hmac

from .models import normalize_email
from .signals import email_taken

log = logging.getLogger(__name__)

GOOD_FOR = 24 * 60 * 60
SALT = "accounts.email_change"
SUBJECT = "Confirm your new email address for A Notion To Ponder"
WARNING_SUBJECT = "Your A Notion To Ponder email address is being changed"


def _state(user):
    """Changes when the password or address does, which ends any link made before."""
    return salted_hmac(SALT, f"{user.password}\0{user.email}", algorithm="sha256").hexdigest()


def request_change(user, new_email, request):
    """Email a link to the new address and a warning to the old. Returns whether the link was sent."""
    token = signing.dumps({"user": user.pk, "email": new_email, "state": _state(user)}, salt=SALT)
    context = {
        "user": user,
        "new_email": new_email,
        "link": request.build_absolute_uri(reverse("confirm-email", args=[token])),
        "reset": request.build_absolute_uri(reverse("password_reset")),
    }
    try:
        # The warning first: a change must never go ahead without one.
        if user.email:
            send_mail(WARNING_SUBJECT, render_to_string("accounts/email_change_warning.txt", context), None, [user.email])
        send_mail(SUBJECT, render_to_string("accounts/email_change_confirm.txt", context), None, [new_email])
    except Exception:
        log.exception("Failed to send an email change for user %s", user.pk)
        return False
    return True


def read(token):
    """(user, new address) for a link that still works, else (None, None)."""
    try:
        data = signing.loads(token, salt=SALT, max_age=GOOD_FOR)
    except signing.BadSignature:  # includes expired
        return None, None
    user = get_user_model().objects.filter(pk=data["user"], is_active=True).first()
    if user is None or data["state"] != _state(user) or email_taken(data["email"], user):
        return None, None
    return user, data["email"]


def confirm(token):
    """Make the change. Returns the user, or None if the link does not work."""
    with transaction.atomic():
        user, email = read(token)
        if user:
            user.email = normalize_email(email)
            user.save(update_fields=["email"])
        return user
