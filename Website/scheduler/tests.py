"""The timezone data, the conversion, and the page.

The first two classes prove the timezone data itself. ``zoneinfo`` looks for the operating system's database first and falls back to
the ``tzdata`` package. macOS and Linux have a system copy; Windows has none. So
on a Mac or on the server these checks would pass even if ``tzdata`` were missing
from requirements.txt, and the failure would appear only on Windows. Each check
therefore runs twice: once as this machine normally resolves zones, and once with
the system copy hidden, so the pinned package has to answer.
"""

import zoneinfo
from datetime import datetime

import tzdata
from django.contrib.auth.models import Permission, User
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from . import convert as convert_module
from .models import Participant

# IANA ids, never abbreviations: "IST" alone names three different offsets.
CHICAGO = "America/Chicago"
LONDON = "Europe/London"
KOLKATA = "Asia/Kolkata"
SYDNEY = "Australia/Sydney"

FMT = "%Y-%m-%d %H:%M %Z"


def convert(naive, source, target):
    # no_cache, because ZoneInfo() remembers zones already loaded from the system
    # copy and would hide a missing package.
    instant = naive.replace(tzinfo=zoneinfo.ZoneInfo.no_cache(source))
    return instant.astimezone(zoneinfo.ZoneInfo.no_cache(target)).strftime(FMT)


class SystemZoneDataTests(SimpleTestCase):
    """Zones as this machine normally resolves them."""

    def test_known_conversion_crosses_midnight_into_sydney(self):
        nine_am = datetime(2026, 10, 12, 9, 0)
        self.assertEqual(convert(nine_am, CHICAGO, CHICAGO), "2026-10-12 09:00 CDT")
        self.assertEqual(convert(nine_am, CHICAGO, LONDON), "2026-10-12 15:00 BST")
        self.assertEqual(convert(nine_am, CHICAGO, KOLKATA), "2026-10-12 19:30 IST")
        self.assertEqual(convert(nine_am, CHICAGO, SYDNEY), "2026-10-13 01:00 AEDT")

    def test_chicago_to_sydney_gap_is_not_constant(self):
        # 9 AM in Chicago on three 2027 dates: winter, after only Chicago has
        # shifted, and after Sydney has shifted too.
        for day, expected in [
            (datetime(2027, 1, 15, 9), "2027-01-16 02:00 AEDT"),
            (datetime(2027, 3, 22, 9), "2027-03-23 01:00 AEDT"),
            (datetime(2027, 4, 12, 9), "2027-04-13 00:00 AEST"),
        ]:
            with self.subTest(day=day):
                self.assertEqual(convert(day, CHICAGO, SYDNEY), expected)


class PinnedPackageZoneDataTests(SystemZoneDataTests):
    """The same checks with only the pinned ``tzdata`` package, as on Windows."""

    def setUp(self):
        original = zoneinfo.TZPATH
        self.addCleanup(zoneinfo.reset_tzpath, to=original)
        zoneinfo.reset_tzpath(to=[])


class ConvertTests(SimpleTestCase):
    """The awkward dates (scope §2), which is where these tools go wrong."""

    PEOPLE = [("Austin", CHICAGO), ("London", LONDON), ("India", KOLKATA), ("Sydney", SYDNEY)]

    def rows(self, naive, source=CHICAGO, people=None, second=False):
        instant = convert_module.resolve(naive, source, second=second)
        return convert_module.build_rows(instant, source, people or self.PEOPLE)

    def times(self, *args, **kwargs):
        return [row.local.strftime("%m-%d %H:%M %Z") for row in self.rows(*args, **kwargs)]

    def test_dates_around_each_clock_change(self):
        for naive, expected in {
            # US has changed, UK has not: London is 5 hours ahead, not 6.
            datetime(2027, 3, 22, 9): ["03-22 09:00 CDT", "03-22 14:00 GMT", "03-22 19:30 IST", "03-23 01:00 AEDT"],
            # UK has changed as well; Sydney changes back on April 4.
            datetime(2027, 4, 2, 9): ["04-02 09:00 CDT", "04-02 15:00 BST", "04-02 19:30 IST", "04-03 01:00 AEDT"],
            datetime(2027, 4, 5, 9): ["04-05 09:00 CDT", "04-05 15:00 BST", "04-05 19:30 IST", "04-06 00:00 AEST"],
            # UK has changed back, US has not.
            datetime(2027, 11, 2, 9): ["11-02 09:00 CDT", "11-02 14:00 GMT", "11-02 19:30 IST", "11-03 01:00 AEDT"],
        }.items():
            with self.subTest(naive=naive):
                self.assertEqual(self.times(naive), expected)

    def test_day_delta_goes_both_ways(self):
        self.assertEqual([r.day_delta for r in self.rows(datetime(2026, 10, 12, 9))], [0, 0, 0, 1])
        self.assertEqual(
            [r.day_delta for r in self.rows(datetime(2026, 10, 13, 9), source=SYDNEY)], [-1, -1, 0, 0]
        )

    def test_skipped_hour_is_refused_not_shifted(self):
        with self.assertRaises(convert_module.NonexistentTime):
            convert_module.resolve(datetime(2027, 3, 14, 2, 30), CHICAGO)
        self.assertFalse(convert_module.is_ambiguous(datetime(2027, 3, 14, 2, 30), CHICAGO))

    def test_repeated_hour_can_mean_either_one(self):
        twice = datetime(2027, 11, 7, 1, 30)
        self.assertTrue(convert_module.is_ambiguous(twice, CHICAGO))
        self.assertFalse(convert_module.is_ambiguous(datetime(2027, 11, 7, 9), CHICAGO))
        self.assertEqual(self.times(twice)[1], "11-07 06:30 GMT")
        self.assertEqual(self.times(twice, second=True)[1], "11-07 07:30 GMT")

    def test_people_in_one_zone_share_a_row(self):
        rows = self.rows(datetime(2026, 10, 12, 9), people=[("Austin", CHICAGO), ("India", KOLKATA), ("Me", CHICAGO)])
        self.assertEqual([r.label for r in rows], ["Austin / Me", "India"])

    def test_invite_text_in_both_clocks(self):
        rows = self.rows(datetime(2026, 10, 12, 9))
        self.assertEqual(convert_module.invite_text(rows, "12"), (
            "Mon, Oct 12, 2026\n"
            "Austin   9:00 AM CDT\n"
            "London   3:00 PM BST\n"
            "India    7:30 PM IST\n"
            "Sydney   1:00 AM AEDT (Tue, Oct 13)"
        ))
        self.assertIn("India    19:30 IST", convert_module.invite_text(rows, "24"))

    def test_noon_and_midnight(self):
        self.assertEqual(convert_module.format_time(datetime(2026, 1, 1, 0, 5), "12"), "12:05 AM")
        self.assertEqual(convert_module.format_time(datetime(2026, 1, 1, 12, 5), "12"), "12:05 PM")
        self.assertEqual(convert_module.format_time(datetime(2026, 1, 1, 0, 5), "24"), "00:05")

    def test_offsets(self):
        moment = datetime(2026, 10, 12, 9, tzinfo=zoneinfo.ZoneInfo(KOLKATA))
        self.assertEqual(convert_module.format_offset(moment), "UTC+5:30")
        self.assertEqual(convert_module.format_offset(moment.astimezone(zoneinfo.ZoneInfo(CHICAGO))), "UTC-5")

    def test_database_version_names_the_copy_in_use(self):
        self.assertRegex(convert_module.tz_database_version(), r"^20\d\d[a-z]")
        self.addCleanup(zoneinfo.reset_tzpath, to=zoneinfo.TZPATH)
        zoneinfo.reset_tzpath(to=[])
        self.assertEqual(convert_module.tz_database_version(), tzdata.IANA_VERSION)


class SchedulerPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("scheduler-home")
        cls.user = User.objects.create_user("owner", password="pw-for-test-only")
        cls.user.user_permissions.add(Permission.objects.get(
            codename="view_dashboard", content_type__app_label="scheduler"
        ))

    def get(self, **params):
        self.client.force_login(self.user)
        return self.client.get(self.url, {
            "time": "09:00", "date": "2026-10-12", "zone": CHICAGO, "clock": "12", **params
        })

    def test_anonymous_visitor_is_sent_to_login(self):
        self.assertRedirects(self.client.get(self.url), f"{reverse('login')}?next={self.url}")

    def test_staff_without_the_permission_is_refused(self):
        self.client.force_login(User.objects.create_user("author", password="x", is_staff=True))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_first_visit_starts_in_austin_with_everyone(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual([r["label"] for r in response.context["rows"]], ["Austin", "London", "India", "Sydney"])
        self.assertTrue(response.context["rows"][0]["is_source"])

    def test_next_day_is_marked(self):
        response = self.get()
        self.assertContains(response, "+1 day", count=1)
        self.assertContains(response, "Sydney   1:00 AM AEDT (Tue, Oct 13)")

    def test_clock_choice_is_remembered(self):
        self.assertContains(self.get(clock="24"), "Sydney   01:00 AEDT")
        self.assertEqual(self.client.get(self.url).context["data"]["clock"], "24")

    def test_unticking_people_keeps_only_the_source(self):
        response = self.get(sent="1")
        self.assertEqual([r["label"] for r in response.context["rows"]], ["Austin"])

    def test_not_ticked_by_default_is_offered_but_not_shown(self):
        Participant.objects.create(label="Tokyo", iana_zone="Asia/Tokyo", is_default=False, sort_order=99)
        response = self.get()
        self.assertNotIn("Tokyo", response.context["invite"])
        self.assertContains(response, "Tokyo")

    def test_skipped_and_repeated_hours_are_explained(self):
        response = self.get(date="2027-03-14", time="02:30")
        self.assertContains(response, "2:30 AM doesn&#x27;t exist in Austin on Sun, Mar 14, 2027")
        self.assertNotIn("rows", response.context)
        self.assertContains(self.get(date="2027-11-07", time="01:30"), "This time happens twice in Austin")

    def test_bad_input_gives_a_message_not_a_crash(self):
        for params in (
            {"date": "0001-01-01"}, {"date": "nope"}, {"time": "25:00"}, {"time": ""},
            {"zone": "IST"}, {"clock": "13"}, {"sent": "1", "who": ["x", "-1", "9" * 40]},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.get(**params).status_code, 200)
        self.assertContains(self.get(time=""), "Pick a time.")

    def test_labels_are_escaped(self):
        Participant.objects.create(label="<script>x</script>", iana_zone="Asia/Tokyo")
        self.assertNotContains(self.get(), "<script>x</script>")

    def test_no_people_points_at_the_admin(self):
        Participant.objects.all().delete()
        self.assertContains(self.get(), "Nobody is set up yet")

    def test_abbreviations_cannot_be_saved(self):
        with self.assertRaises(ValidationError):
            Participant(label="India", iana_zone="IST").full_clean()

    def test_admin_add_form_works(self):
        self.client.force_login(User.objects.create_superuser("root", password="x"))
        url = reverse("admin:scheduler_participant_add")
        self.assertContains(self.client.get(url), "Asia/Tokyo")
        self.client.post(url, {"label": "Tokyo", "iana_zone": "Asia/Tokyo", "sort_order": 50, "is_active": "on"})
        self.assertTrue(Participant.objects.filter(label="Tokyo", is_default=False).exists())

    def test_portfolio_card_shows_only_to_people_who_can_open_it(self):
        portfolio = reverse("portfolio")
        link = f'href="{self.url}"'
        self.assertNotContains(self.client.get(portfolio), "Private Tools")

        self.client.force_login(User.objects.create_user("author", password="x", is_staff=True))
        self.assertNotContains(self.client.get(portfolio), link)

        self.client.force_login(self.user)
        self.assertContains(self.client.get(portfolio), link)
