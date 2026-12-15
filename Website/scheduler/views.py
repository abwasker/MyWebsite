"""The scheduler page: one time in, everyone's local time and an invite out.

* **Gated on ``scheduler.view_dashboard``**, the same pattern and reasoning as
  ``listening/views.py``. ⚠️ The permission belongs to nobody after a deploy; it
  has to be granted once or the page answers 403.
* **Every state is a GET URL.** The browser script only re-requests this page and
  swaps the results in, so all the date logic lives in ``convert.py`` and the page
  still works without JavaScript.
"""

import datetime
import zoneinfo

from django.conf import settings
from django.contrib.auth.decorators import login_required, permission_required
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET

from . import convert
from .forms import MeetingForm
from .models import Participant

SCHEDULER_PERMISSION = "scheduler.view_dashboard"
CLOCK_COOKIE = "scheduler_clock"
CLOCKS = (convert.CLOCK_12, convert.CLOCK_24)


def _next_full_hour(iana_zone):
    now = timezone.now().astimezone(zoneinfo.ZoneInfo(iana_zone))
    return now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)


def _calculate(form, chosen, people, second):
    """Results for a valid form, or ``{"error": ...}`` for a skipped hour."""
    zone, clock = form.cleaned_data["zone"], form.cleaned_data["clock"]
    naive = datetime.datetime.combine(form.cleaned_data["date"], form.cleaned_data["time"])

    source_label = next(p.label for p in people if p.iana_zone == zone)
    try:
        instant = convert.resolve(naive, zone, second=second)
    except convert.NonexistentTime:
        return {"error": (
            f"{convert.format_time(naive, clock)} doesn't exist in {source_label} on "
            f"{convert.format_date(naive, year=True)}: the clocks jump forward past it. "
            "Pick a time an hour earlier or later."
        )}

    # The source always appears: every "+1 day" is measured against it.
    shown = [p for p in people if p.pk in chosen or p.iana_zone == zone]
    rows = convert.build_rows(instant, zone, [(p.label, p.iana_zone) for p in shown])
    return {
        "rows": [
            {
                "label": row.label,
                "time": convert.format_time(row.local, clock),
                "date": convert.format_date(row.local),
                "abbreviation": row.local.tzname(),
                "offset": convert.format_offset(row.local),
                "day_delta": convert.format_day_delta(row.day_delta),
                "is_source": row.is_source,
            }
            for row in rows
        ],
        "invite": convert.invite_text(rows, clock),
        "ambiguous": convert.is_ambiguous(naive, zone),
        "second": second,
        "source_label": source_label,
    }


@login_required
@permission_required(SCHEDULER_PERMISSION, raise_exception=True)
@require_GET
def scheduler_home(request):
    """The converter. Requires scheduler.view_dashboard."""
    people = list(Participant.objects.filter(is_active=True))
    context = {"people": people, "tz_version": convert.tz_database_version()}
    if not people:
        return render(request, "scheduler/scheduler_home.html", context)

    # One option per zone, named after everyone in it.
    zones = {}
    for person in people:
        zones.setdefault(person.iana_zone, []).append(person.label)
    zones = [(zone, " / ".join(labels)) for zone, labels in zones.items()]

    remembered = request.COOKIES.get(CLOCK_COOKIE)
    start = _next_full_hour(people[0].iana_zone)
    data = {
        "date": start.date().isoformat(),
        "time": start.strftime("%H:%M"),
        "zone": people[0].iana_zone,
        "clock": remembered if remembered in CLOCKS else convert.CLOCK_12,
    }
    data.update({key: request.GET[key] for key in data if key in request.GET})

    # An unticked box sends nothing at all, so `sent` is what tells "nobody
    # ticked" apart from "first visit".
    if "sent" in request.GET:
        chosen = {int(pk) for pk in request.GET.getlist("who") if pk.isdecimal()}
    else:
        chosen = {p.pk for p in people if p.is_default}

    form = MeetingForm(data, zones=zones)
    context.update(form=form, data=data, zones=zones, chosen=chosen,
                   clocks=form.fields["clock"].choices)
    if form.is_valid():
        context.update(_calculate(form, chosen, people, request.GET.get("second") == "1"))

    response = render(request, "scheduler/scheduler_home.html", context)
    if form.is_valid() and form.cleaned_data["clock"] != remembered:
        response.set_cookie(
            CLOCK_COOKIE, form.cleaned_data["clock"], max_age=365 * 24 * 3600,
            httponly=True, samesite="Lax", secure=settings.SESSION_COOKIE_SECURE,
        )
    return response
