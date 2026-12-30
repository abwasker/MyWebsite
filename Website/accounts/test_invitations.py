import re
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import invitations
from .models import Invitation

PASSWORD = "a-long-enough-passphrase"
BROKEN_MAIL = override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
                                EMAIL_HOST="127.0.0.1", EMAIL_PORT=1)


class InvitationCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner", "owner@example.com", PASSWORD)
        cls.url = reverse("invitations")

    def setUp(self):
        self.client.force_login(self.owner)
        self.guest = self.client_class()

    def invite(self, email="ann@example.com", note=""):
        return self.client.post(self.url, {"email": email, "note": note}, follow=True)

    def link(self):
        return re.search(r"http://testserver(/accounts/join/\S+)", mail.outbox[-1].body).group(1)

    def join(self, link, **changes):
        return self.guest.post(link, {"username": "ann", "display_name": "Ann W", "password1": PASSWORD,
                                      "password2": PASSWORD, **changes})


class InvitingTests(InvitationCase):
    def test_only_a_superuser_can_open_or_use_these_pages(self):
        self.invite()
        pk = Invitation.objects.get().pk
        pages = [self.url, reverse("invitation-resend", args=[pk]), reverse("invitation-cancel", args=[pk])]
        staff = User.objects.create_user("staff", is_staff=True)
        for page in pages:
            self.assertRedirects(self.guest.post(page), f"{reverse('login')}?next={page}")
        self.guest.force_login(staff)
        for page in pages:
            self.assertEqual(self.guest.post(page, {"email": "x@example.com"}).status_code, 403)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(Invitation.objects.count(), 1)

    def test_the_email(self):
        page = self.invite("Ann@Example.com", "See you Sunday & <3")
        self.assertContains(page, "Invitation sent to ann@example.com")
        message = mail.outbox[0]
        self.assertEqual(message.to, ["ann@example.com"])
        self.assertEqual(message.subject, "Anosh invited you to A Notion To Ponder")
        self.assertTrue(message.body.startswith("Greetings,\n\nAs a family member or friend of Anosh, you have been invited"))
        self.assertIn("A note from Anosh:\nSee you Sunday & <3\n", message.body)
        self.invite("bob@example.com")
        self.assertNotIn("A note from", mail.outbox[1].body)

    def test_the_link_itself_is_never_stored(self):
        self.invite()
        token = self.link().split("/")[3]
        self.assertGreater(len(token), 40)
        self.assertNotIn(token, str(list(Invitation.objects.values())))

    def test_page_says_exactly_what_to_look_for(self):
        with self.settings(DEFAULT_FROM_EMAIL="A Notion To Ponder <site@example.com>"):
            page = self.invite()
        self.assertContains(page, "from A Notion To Ponder &lt;site@example.com&gt; with the subject")
        self.assertContains(page, "check your spam folder")

    def test_refuses_members_and_repeat_invitations(self):
        self.assertContains(self.invite("OWNER@example.com"), "already has an account")
        self.invite()
        self.assertContains(self.invite("ANN@example.com"), "already has an invitation")
        self.assertEqual(len(mail.outbox), 1)

    def test_sending_again_replaces_the_link(self):
        self.invite()
        old = self.link()
        self.client.post(reverse("invitation-resend", args=[Invitation.objects.get().pk]))
        self.assertNotEqual(self.link(), old)
        self.assertContains(self.guest.get(old), "No Longer Works")
        self.assertContains(self.guest.get(self.link()), "Create Your Account")

    def test_canceling_ends_the_link(self):
        self.invite()
        self.client.post(reverse("invitation-cancel", args=[Invitation.objects.get().pk]))
        self.assertContains(self.join(self.link()), "No Longer Works")
        self.assertFalse(User.objects.filter(username="ann").exists())

    def test_a_failed_email_is_reported_and_can_be_sent_again(self):
        with BROKEN_MAIL, self.assertLogs("accounts.invitations", "ERROR"):
            page = self.invite()
        self.assertContains(page, "could not be sent")
        self.assertContains(page, "Not sent.")
        self.assertNotContains(page, "Message to text them")
        self.client.post(reverse("invitation-resend", args=[Invitation.objects.get().pk]))
        self.assertIsNotNone(Invitation.objects.get().sent_at)
        self.assertEqual(self.guest.get(self.link()).status_code, 200)


class JoiningTests(InvitationCase):
    def setUp(self):
        super().setUp()
        self.invite()

    def test_creates_the_account_and_logs_them_in(self):
        page = self.join(self.link())
        self.assertRedirects(page, reverse("home"))
        self.assertContains(self.guest.get(reverse("home")), "Log out")
        # Django admin refuses them, so the menu must not offer it.
        self.assertNotContains(self.guest.get(reverse("home")), 'href="/admin/"')
        self.assertContains(self.client.get(reverse("home")), 'href="/admin/"')
        user = User.objects.get(username="ann")
        self.assertEqual((user.email, user.profile.email, user.profile.display_name),
                         ("ann@example.com", "ann@example.com", "Ann W"))
        self.assertEqual([g.name for g in user.groups.all()], ["Friends and family"])
        self.assertFalse(user.is_staff or user.is_superuser)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertContains(self.client.get(self.url), "Ann W")

    def test_works_once(self):
        self.join(self.link())
        self.guest.logout()
        for page in (self.guest.get(self.link()), self.join(self.link(), username="second")):
            self.assertContains(page, "No Longer Works")
        self.assertEqual(User.objects.count(), 2)

    def test_two_submissions_at_once_make_one_account(self):
        """The second passes the page's first check, then meets the one under the lock."""
        token = self.link().split("/")[3]
        self.join(self.link())
        form = mock.Mock()
        self.assertIsNone(invitations.accept(token, form))
        form.save.assert_not_called()

    def test_opening_the_link_does_not_use_it_up(self):
        for _ in range(3):  # mail scanners open links before the person does
            self.assertContains(self.guest.get(self.link()), "Create Your Account")

    def test_expires_after_seven_days(self):
        for days, text in [(6, "Create Your Account"), (8, "No Longer Works")]:
            with mock.patch("accounts.models.timezone.now", return_value=timezone.now() + timedelta(days=days)):
                self.assertContains(self.guest.get(self.link()), text)

    def test_the_visitor_cannot_choose_the_email_or_powers(self):
        self.join(self.link(), email="other@example.com", is_superuser="on", is_staff="on")
        user = User.objects.get(username="ann")
        self.assertEqual(user.email, "ann@example.com")
        self.assertFalse(user.is_staff or user.is_superuser)

    def test_rules_are_enforced(self):
        User.objects.create_user("Taken")
        for change in ({"username": "taken"}, {"username": "ab"}, {"username": "\u00e1nn"}, {"username": "a b c"},
                       {"display_name": "  "}, {"password2": "something-else-entirely"},
                       {"password1": "short7!x", "password2": "short7!x"},
                       {"password1": "ann@example.com", "password2": "ann@example.com"}):
            with self.subTest(change=change):
                self.assertContains(self.join(self.link(), **change), "errorlist")
        self.assertFalse(User.objects.filter(username__in=["ann", "ab"]).exists())
        self.assertIsNone(Invitation.objects.get().accepted_at)

    def test_people_who_already_have_an_account(self):
        self.assertContains(self.client.get(self.link()), "logged in as owner")
        User.objects.create_user("ann2", "ann@example.com")
        self.assertContains(self.guest.get(self.link()), "already an account with the email address")

    def test_deleting_the_account_deletes_the_invitation(self):
        self.join(self.link())
        User.objects.get(username="ann").delete()
        self.assertFalse(Invitation.objects.exists())

    def test_page_is_not_cached_and_its_link_is_not_logged(self):
        self.assertIn("no-store", self.guest.get(self.link())["Cache-Control"])
        with tempfile.TemporaryDirectory() as folder:
            with override_settings(BASE_DIR=Path(folder)):
                self.client_class().get(self.link())
            log = (Path(folder) / "logs" / "page_access.log").read_text()
        self.assertIn("/accounts/join/[hidden]/", log)
        self.assertNotIn(self.link(), log)


class OtherPagesTests(TestCase):
    @override_settings(DEFAULT_FROM_EMAIL="A Notion To Ponder <site@example.com>")
    def test_reset_page_says_exactly_what_to_look_for(self):
        page = self.client.get(reverse("password_reset_done"))
        for text in ("spam", "<dd>A Notion To Ponder</dd>", "<dd>site@example.com</dd>",
                     "<dd>Reset your A Notion To Ponder password</dd>"):
            self.assertContains(page, text)

    def test_signup_stays_closed(self):
        self.client.post(reverse("signup"), {"username": "x", "password1": PASSWORD, "password2": PASSWORD})
        self.assertFalse(User.objects.exists())
