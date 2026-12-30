"""The public Tools page and the Portfolio's tool cards.

The rule under test: visitors see the public tools and no trace of the private
ones; a private card appears only to people who can open the page it leads to,
and that page still refuses everyone else by itself.
"""

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from learning.models import LearningPath

from .tools import PRIVATE_TOOLS, private_tools_for, public_tools

PUBLIC = ["Speed Reader", "Eye Speed Trainer", "Interval Ladder"]
PRIVATE = ["Meeting Times", "Listening", "Demo: Study"]


def permission(dotted):
    app_label, codename = dotted.split(".")
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


class ToolsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.url = reverse("tools")
        LearningPath.objects.create(slug="demo", title="Demo", is_public=True, moc_filename="Demo MOC")
        LearningPath.objects.create(slug="draft", title="Draft", is_public=False, moc_filename="Draft MOC")
        cls.nobody = User.objects.create_user("author", password="x", is_staff=True)
        cls.scheduler_only = User.objects.create_user("planner", password="x")
        cls.scheduler_only.user_permissions.add(permission("scheduler.view_dashboard"))
        cls.everything = User.objects.create_user("owner", password="x")
        cls.everything.user_permissions.add(*[permission(t["permission"]) for t in PRIVATE_TOOLS])

    def names(self, user=None):
        """(public names, private names) as this person's page lists them."""
        self.client.force_login(user) if user else self.client.logout()
        context = self.client.get(self.url).context
        return tuple([t["name"] for t in context[key]] for key in ("public_tools", "private_tools"))

    def test_people_without_access_see_no_trace_of_private_tools(self):
        for user in (None, self.nobody):
            with self.subTest(user=user):
                self.assertEqual(self.names(user), (PUBLIC, []))
                for page in (self.url, reverse("portfolio")):
                    response = self.client.get(page)
                    self.assertEqual(response.status_code, 200)
                    for card in private_tools_for(self.everything):
                        self.assertNotContains(response, card["url"])
                self.assertNotContains(self.client.get(self.url), "Private")

    def test_each_person_sees_only_their_private_tools(self):
        self.assertEqual(self.names(self.scheduler_only), (PUBLIC, ["Meeting Times"]))
        self.assertEqual(self.names(self.everything), (PUBLIC, PRIVATE))
        self.assertEqual(self.names(User.objects.create_superuser("root", password="x")),
                         (PUBLIC, PRIVATE + ["Invitations"]))

    def test_public_cards_open_for_everyone(self):
        for card in public_tools():
            with self.subTest(card=card["name"]):
                self.assertEqual(self.client.get(card["url"]).status_code, 200)

    def test_eye_speed_trainer_is_linked_from_portfolio_and_speed_reader(self):
        """Both links Anosh asked for. The Portfolio's URL is a hardcoded string."""
        link = f'href="{reverse("eye-speed-trainer")}"'
        for page in ("portfolio", "speed-reader"):
            with self.subTest(page=page):
                self.assertContains(self.client.get(reverse(page)), link)

    def test_every_private_card_leads_to_a_page_that_gates_itself(self):
        cards = private_tools_for(self.everything)
        self.assertEqual(len(cards), 3)
        for card in cards:
            with self.subTest(card=card["name"]):
                self.client.logout()
                self.assertEqual(self.client.get(card["url"]).status_code, 302)
                self.client.force_login(self.nobody)
                self.assertEqual(self.client.get(card["url"]).status_code, 403)
                self.client.force_login(self.everything)
                self.assertEqual(self.client.get(card["url"]).status_code, 200)

    def test_menu_links_to_it_for_everyone(self):
        # About has no tool links of its own, so this sees only the menu.
        response = self.client.get(reverse("about"))
        self.assertContains(response, f'href="{self.url}"')
        # Tools took the Speed Reader's place, so the page must still lead there.
        self.assertNotContains(response, f'href="{reverse("speed-reader")}"')
        self.assertContains(self.client.get(self.url), f'href="{reverse("speed-reader")}"')

    def test_portfolio_shows_permitted_private_tools(self):
        self.client.force_login(self.scheduler_only)
        response = self.client.get(reverse("portfolio"))
        self.assertContains(response, f'href="{reverse("scheduler-home")}"')
        self.assertNotContains(response, f'href="{reverse("listening-home")}"')
