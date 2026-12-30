"""Sending an invitation, and turning one into an account."""

import logging

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import Invitation

log = logging.getLogger(__name__)

SUBJECT = "Anosh invited you to A Notion To Ponder"
GROUP = "Friends and family"  # what it may open is granted to the group, not here


def send(invitation, request):
    """Email a fresh link. Returns whether the mail server accepted it."""
    token = invitation.renew()
    body = render_to_string("accounts/invitation_email.txt", {
        "invitation": invitation,
        "site": request.build_absolute_uri("/"),
        "link": request.build_absolute_uri(reverse("join", args=[token])),
    })
    try:
        send_mail(SUBJECT, body, None, [invitation.email])
    except Exception:
        # The invitation is kept, marked unsent, so it can be sent again.
        log.exception("Failed to send invitation %s", invitation.pk)
        return False
    invitation.sent_at = timezone.now()
    invitation.save(update_fields=["sent_at"])
    return True


def text_message(invitation):
    """What Anosh can text someone, who may otherwise never look in their spam folder."""
    expires = timezone.localtime(invitation.expires_at)
    return (
        f"Hi! I just emailed you an invitation to my website, A Notion To Ponder. "
        f"It's from {settings.DEFAULT_FROM_EMAIL} with the subject “{SUBJECT}”. "
        f"If you don't see it, check your spam folder and mark it “Not spam”. "
        f"The link works until {expires:%B} {expires.day}."
    )


def accept(token, form):
    """Create the account. Returns the user, or None if the link stopped working meanwhile."""
    with transaction.atomic():
        # The lock makes a second submission of the same link wait, then find it used.
        invitation = Invitation.objects.select_for_update().usable(token).first()
        if invitation is None:
            return None
        user = form.save()
        user.profile.display_name = form.cleaned_data["display_name"]
        user.profile.save()
        user.groups.add(Group.objects.get_or_create(name=GROUP)[0])
        invitation.user = user
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["user", "accepted_at"])
        return user
