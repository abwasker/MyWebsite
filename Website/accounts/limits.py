"""Limits on how often something may be done.

Counted in the database, not Django's cache: the cache here is per process, so
each gunicorn worker would allow the full limit again.
"""

import ipaddress
import unicodedata
from datetime import timedelta

from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import Attempt

MINUTE = 60
HOUR = 60 * MINUTE
DAY = 24 * HOUR

# (how many, in how many seconds)
LOGIN_PER_ACCOUNT_AND_VISITOR = (5, 15 * MINUTE)
LOGIN_PER_VISITOR = (30, 15 * MINUTE)
RESET_PER_EMAIL = (3, HOUR)
RESET_PER_VISITOR = (10, HOUR)
CONFIRM_PASSWORD = (5, 15 * MINUTE)
EMAIL_CHANGE = (5, DAY)
COMMENT_WAIT = (1, 20)
COMMENT_PER_DAY = (20, DAY)

KEEP = timedelta(seconds=2 * DAY)  # must exceed the longest window above


def _key(*parts):
    return salted_hmac("accounts.limits", "\0".join(map(str, parts)), algorithm="sha256").hexdigest()


def hit(limit, *parts):
    """Count one attempt. Returns it if allowed, or None if over the limit.

    Records first and counts second, so attempts sent at the same moment cannot
    all slip under the limit. A refused attempt is not kept: waiting out the
    window always works, however often someone retries meanwhile.
    """
    most, seconds = limit
    now = timezone.now()
    Attempt.objects.filter(created_at__lt=now - KEEP).delete()
    key = _key(*parts)
    attempt = Attempt.objects.create(key=key, created_at=now)
    if Attempt.objects.filter(key=key, created_at__gt=now - timedelta(seconds=seconds)).count() > most:
        attempt.delete()
        return None
    return attempt


def clear(*parts):
    Attempt.objects.filter(key=_key(*parts)).delete()


def visitor(request):
    """Who is asking, as an address.

    nginx always overwrites X-Real-IP with the address Cloudflare reports, so a
    visitor cannot choose it. Without nginx (local development) it is absent.
    An IPv6 household holds a whole /64 of addresses, so that counts as one.
    """
    raw = request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR") or ""
    try:
        address = ipaddress.ip_address(raw.strip())
    except ValueError:
        return "unknown"
    if address.version == 6:
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def login_name(username):
    """One name for every spelling MySQL treats as the same username.

    Its comparison ignores case and accents, so without this "anosh", "ANOSH"
    and "anósh" would each get their own set of guesses at one account.
    """
    decomposed = unicodedata.normalize("NFKD", username or "")
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold().strip()


def login_parts(request, username):
    return ("login", login_name(username), visitor(request))
