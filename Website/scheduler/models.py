"""The saved people, and the permission that gates the page.

Scope: [[Timezone Meeting Scheduler]] §4. Meetings are deliberately not stored:
the calendar invite is the record.
"""

import zoneinfo

from django.core.exceptions import ValidationError
from django.db import models


def validate_iana_zone(value):
    if value not in zoneinfo.available_timezones():
        raise ValidationError(
            "%(value)s is not a timezone ID. Use one like America/Chicago, not CDT.",
            params={"value": value},
        )


class Participant(models.Model):
    """A person or place whose local time the scheduler shows."""

    label = models.CharField(
        max_length=60, help_text="What the page and the invite call them, e.g. Austin."
    )
    # An IANA id, never an abbreviation: "IST" alone names three different offsets.
    iana_zone = models.CharField(
        "timezone", max_length=64, validators=[validate_iana_zone]
    )
    is_default = models.BooleanField(
        "ticked by default", default=True,
        help_text="Include them in every new conversion.",
    )
    sort_order = models.PositiveSmallIntegerField(
        default=0, help_text="Lowest first. The first one is the starting timezone."
    )
    is_active = models.BooleanField(
        "active", default=True, help_text="Untick to hide them without deleting."
    )

    class Meta:
        ordering = ["sort_order", "label", "pk"]

    def __str__(self):
        return self.label


class SchedulerAccess(models.Model):
    """Permission anchor. No table, no rows, never instantiated.

    The same pattern as ``listening.ListeningAccess``, whose docstring explains
    why the gate is a permission and not ``is_staff``.
    """

    class Meta:
        managed = False            # no CREATE TABLE
        default_permissions = ()   # and none of the add/change/delete/view four
        permissions = [("view_dashboard", "Can view the scheduler")]
