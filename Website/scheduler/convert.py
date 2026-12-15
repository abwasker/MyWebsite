"""Timezone conversion (scope: [[Timezone Meeting Scheduler]] §2, §4).

The whole method: take a wall-clock time plus its IANA zone, resolve it to one
instant, then render that instant in every other zone. No offset is ever stored
or added by hand, because the gaps between these zones change several times a
year and each zone changes on its own dates.

Pure functions, no models and no requests, so the awkward dates are easy to test.
"""

import zoneinfo
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

CLOCK_12 = "12"
CLOCK_24 = "24"

# strftime("%a") and ("%b") follow the server's locale; these do not.
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class NonexistentTime(ValueError):
    """The clocks jump over this wall time, so it never happens in that zone."""


@dataclass(frozen=True)
class Row:
    """One zone's answer. ``day_delta`` is relative to the source's date."""

    label: str
    iana_zone: str
    local: datetime
    day_delta: int
    is_source: bool


def is_ambiguous(naive, iana_zone):
    """True when the clocks go back over this wall time, so it happens twice."""
    zone = zoneinfo.ZoneInfo(iana_zone)
    first = naive.replace(tzinfo=zone, fold=0).utcoffset()
    second = naive.replace(tzinfo=zone, fold=1).utcoffset()
    # In a skipped hour the two also differ, but the other way round.
    return first > second


def resolve(naive, iana_zone, second=False):
    """The instant, in UTC, at which ``iana_zone``'s clocks read ``naive``.

    Python never complains about a wall time that does not exist; it quietly
    picks a neighbouring hour. Converting to UTC and back exposes that, because
    the result no longer matches what was typed.
    """
    zone = zoneinfo.ZoneInfo(iana_zone)
    instant = naive.replace(tzinfo=zone, fold=int(second)).astimezone(timezone.utc)
    if instant.astimezone(zone).replace(tzinfo=None) != naive:
        raise NonexistentTime(f"{naive} does not exist in {iana_zone}")
    return instant


def build_rows(instant, source_zone, people):
    """Render ``instant`` for each ``(label, iana_zone)``, in the order given.

    People sharing a zone are merged into one row, so the invite never lists the
    same time twice.
    """
    labels = {}
    for label, iana_zone in people:
        labels.setdefault(iana_zone, []).append(label)

    source_date = instant.astimezone(zoneinfo.ZoneInfo(source_zone)).date()
    rows = []
    for iana_zone, names in labels.items():
        local = instant.astimezone(zoneinfo.ZoneInfo(iana_zone))
        rows.append(Row(
            label=" / ".join(names),
            iana_zone=iana_zone,
            local=local,
            day_delta=(local.date() - source_date).days,
            is_source=iana_zone == source_zone,
        ))
    return rows


def format_time(moment, clock):
    if clock == CLOCK_24:
        return f"{moment.hour:02d}:{moment.minute:02d}"
    suffix = "AM" if moment.hour < 12 else "PM"
    return f"{moment.hour % 12 or 12}:{moment.minute:02d} {suffix}"


def format_date(moment, year=False):
    text = f"{_DAYS[moment.weekday()]}, {_MONTHS[moment.month - 1]} {moment.day}"
    return f"{text}, {moment.year}" if year else text


def format_day_delta(days):
    """``+1 day``, ``−1 day``, or empty for the same day."""
    if not days:
        return ""
    sign = "+" if days > 0 else "−"
    return f"{sign}{abs(days)} day{'' if abs(days) == 1 else 's'}"


def format_offset(moment):
    """``UTC+5:30``, ``UTC-5``. Unlike an abbreviation, this is unambiguous."""
    minutes = int(moment.utcoffset() / timedelta(minutes=1))
    sign = "-" if minutes < 0 else "+"
    hours, rest = divmod(abs(minutes), 60)
    return f"UTC{sign}{hours}" + (f":{rest:02d}" if rest else "")


def invite_text(rows, clock):
    """The paste-ready block. The heading is the source's date; a line whose date
    differs says so, because that is the mistake this tool exists to prevent."""
    source = next(row for row in rows if row.is_source)
    width = max(len(row.label) for row in rows)
    times = [f"{format_time(row.local, clock)} {row.local.tzname()}" for row in rows]
    lines = [format_date(source.local, year=True)]
    for row, time in zip(rows, times):
        note = f" ({format_date(row.local)})" if row.day_delta else ""
        lines.append(f"{row.label.ljust(width)}   {time}{note}")
    return "\n".join(lines)


def tz_database_version():
    """Version of the database actually answering, e.g. ``2026f``.

    ``zoneinfo`` prefers the operating system's copy over the pinned package, so
    reporting the package's version alone could name data that was not used.
    """
    for directory in map(Path, zoneinfo.TZPATH):
        if not (directory / "UTC").is_file():
            continue
        try:
            if (directory / "+VERSION").is_file():  # macOS
                return (directory / "+VERSION").read_text().strip()
            with open(directory / "tzdata.zi") as source:  # Linux
                return source.readline().removeprefix("# version").strip()
        except OSError:
            return "system copy, version unknown"
    import tzdata

    return tzdata.IANA_VERSION
