import tempfile
from datetime import timedelta
from importlib import import_module
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.contrib.auth.models import User
from django.core import mail
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from blog.models import BlogPost, Comment

from . import limits
from .models import Attempt, Profile

PASSWORD = "a-long-enough-passphrase"
HOME = {"HTTP_X_REAL_IP": "203.0.113.5"}
ELSEWHERE = {"HTTP_X_REAL_IP": "198.51.100.7"}


def later(**kwargs):
    return mock.patch("accounts.limits.timezone.now", return_value=timezone.now() + timedelta(**kwargs))


class ProfileTests(TestCase):
    def test_every_new_user_gets_one(self):
        user = User.objects.create_user("ann", "Ann@Example.com", PASSWORD)
        self.assertEqual(user.profile.email, "ann@example.com")
        self.assertEqual(user.profile.public_name, "Member")

    def test_changing_an_email_moves_the_claim(self):
        ann = User.objects.create_user("ann", "ann@example.com")
        ann.email = "new@example.com"
        ann.save()
        User.objects.create_user("bob", "ann@example.com")  # free again
        with self.assertRaises(ValidationError):
            User.objects.create_user("cat", "NEW@example.com")

    def test_second_account_with_the_same_email_is_never_saved(self):
        User.objects.create_user("ann", "ann@example.com")
        with self.assertRaises(ValidationError):
            User.objects.create_user("bob", "ANN@example.com")
        self.assertFalse(User.objects.filter(username="bob").exists())

    def test_the_database_itself_refuses_duplicates(self):
        User.objects.create_user("ann", "ann@example.com")
        bob = User.objects.create_user("bob")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Profile.objects.filter(user=bob).update(email="ann@example.com")

    def test_any_number_of_accounts_may_have_no_email(self):
        User.objects.create_user("ann")
        User.objects.create_user("bob")
        self.assertEqual(Profile.objects.filter(email=None).count(), 2)

    def test_migration_covers_people_who_already_had_accounts(self):
        create_profiles = import_module("accounts.migrations.0002_profiles_for_existing_users").create_profiles
        User.objects.create_user("ann", "Ann@example.com")
        User.objects.create_user("bob")
        Profile.objects.all().delete()
        create_profiles(apps, None)
        self.assertEqual(set(Profile.objects.values_list("user__username", "email")),
                         {("ann", "ann@example.com"), ("bob", None)})


class PasswordRuleTests(TestCase):
    def test_twelve_characters_for_new_passwords_only(self):
        user = User.objects.create_user("ann", password="tk9$Lmq")  # set before the rule
        page = self.client.post(reverse("login"), {"username": "ann", "password": "tk9$Lmq"})
        self.assertRedirects(page, reverse("home"))
        page = self.client.post(reverse("my-account"), {
            "action": "password", "current_password": "tk9$Lmq", "new_password1": "tk9$Lmqwz4!", "new_password2": "tk9$Lmqwz4!"})
        self.assertIn("at least 12 characters", str(page.context["password_form"].errors))
        user.refresh_from_db()
        self.assertTrue(user.check_password("tk9$Lmq"))


class LoginLimitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("anosh", "a@example.com", PASSWORD)

    def try_login(self, password="wrong", username="anosh", where=HOME, url="login"):
        self.client.logout()
        self.client.post(reverse(url), {"username": username, "password": password}, **where)
        return "_auth_user_id" in self.client.session

    def test_five_wrong_then_even_the_right_password_waits(self):
        for _ in range(5):
            self.assertFalse(self.try_login())
        self.assertFalse(self.try_login(PASSWORD))
        page = self.client.post(reverse("login"), {"username": "anosh", "password": PASSWORD}, **HOME)
        self.assertContains(page, "Too many tries")
        with later(minutes=16):
            self.assertTrue(self.try_login(PASSWORD))

    def test_retrying_while_locked_does_not_extend_the_wait(self):
        for _ in range(5):
            self.try_login()
        with later(minutes=14):
            for _ in range(6):
                self.assertFalse(self.try_login())
        with later(minutes=16):
            self.assertTrue(self.try_login(PASSWORD))

    def test_a_stranger_cannot_lock_the_owner_out(self):
        for _ in range(8):
            self.try_login(where=ELSEWHERE)
        self.assertTrue(self.try_login(PASSWORD))

    def test_a_correct_login_resets_the_count(self):
        for _ in range(3):
            for _ in range(4):
                self.try_login()
            self.assertTrue(self.try_login(PASSWORD))
        # The visitor's own total stays, or anyone with an account could keep resetting it.
        self.assertEqual(Attempt.objects.count(), 12)

    def test_admin_login_shares_the_limit(self):
        for _ in range(5):
            self.try_login(url="admin:login")
        self.assertFalse(self.try_login(PASSWORD, url="admin:login"))
        self.assertFalse(self.try_login(PASSWORD))

    def test_other_spellings_of_a_username_share_its_guesses(self):
        for name in ["anosh", "ANOSH", "Anósh", "anosh ", "ànosh"]:
            self.try_login(username=name)
        self.assertFalse(self.try_login(PASSWORD))

    def test_one_visitor_guessing_across_many_accounts(self):
        for n in range(30):
            self.try_login(username=f"person{n}")
        self.assertFalse(self.try_login(PASSWORD))
        self.assertTrue(self.try_login(PASSWORD, where=ELSEWHERE))

    def test_nothing_identifying_is_stored(self):
        self.try_login()
        stored = "".join(Attempt.objects.values_list("key", flat=True))
        self.assertNotIn("anosh", stored)
        self.assertNotIn("203.0.113.5", stored)


class VisitorTests(SimpleTestCase):
    def visitor(self, **meta):
        return limits.visitor(RequestFactory().get("/", **meta))

    def test_addresses(self):
        self.assertEqual(self.visitor(**HOME), "203.0.113.5")
        self.assertEqual(self.visitor(REMOTE_ADDR="127.0.0.1"), "127.0.0.1")
        self.assertEqual(self.visitor(REMOTE_ADDR=""), "unknown")
        # A header the visitor controls must not matter.
        self.assertEqual(self.visitor(HTTP_X_FORWARDED_FOR="1.2.3.4", **HOME), "203.0.113.5")

    def test_one_ipv6_household_is_one_visitor(self):
        self.assertEqual(self.visitor(HTTP_X_REAL_IP="2001:db8:1:2::1"),
                         self.visitor(HTTP_X_REAL_IP="2001:db8:1:2:ffff::9"))
        self.assertNotEqual(self.visitor(HTTP_X_REAL_IP="2001:db8:1:2::1"),
                            self.visitor(HTTP_X_REAL_IP="2001:db8:1:3::1"))


class ResetLimitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("ann", "ann@example.com", PASSWORD)

    def ask(self, email="ann@example.com", where=HOME):
        return self.client.post(reverse("password_reset"), {"email": email}, **where)

    def test_per_address_from_anywhere(self):
        for n in range(3):
            self.assertEqual(self.ask(where={"HTTP_X_REAL_IP": f"192.0.2.{n}"}).status_code, 302)
        self.assertContains(self.ask("ANN@example.com"), "Too many reset requests")
        self.assertEqual(len(mail.outbox), 3)

    def test_unknown_addresses_are_refused_the_same_way(self):
        for _ in range(3):
            self.ask("nobody@example.com")
        self.assertContains(self.ask("nobody@example.com"), "Too many reset requests")

    def test_per_visitor(self):
        for n in range(10):
            self.ask(f"person{n}@example.com")
        self.assertContains(self.ask(), "Too many reset requests")
        self.assertEqual(self.ask(where=ELSEWHERE).status_code, 302)

    def test_a_reset_ends_a_lockout(self):
        login = {"username": "ann", "password": "wrong"}
        for _ in range(6):
            self.client.post(reverse("login"), login, **HOME)
        self.ask()
        link = mail.outbox[0].body.split("http://testserver")[1].split()[0]
        path = self.client.get(link, follow=True, **HOME).request["PATH_INFO"]
        new = "another-long-passphrase"
        self.client.post(path, {"new_password1": new, "new_password2": new}, **HOME)
        page = self.client.post(reverse("login"), {"username": "ann", "password": new}, **HOME)
        self.assertRedirects(page, reverse("home"))

    def test_page_log_never_holds_a_reset_link(self):
        with tempfile.TemporaryDirectory() as folder:
            with override_settings(BASE_DIR=Path(folder)):
                client = self.client_class()  # builds the middleware with this folder
                client.get("/accounts/reset/MQ/secret-token/")
                client.get("/accounts/reset/done/")
            log = (Path(folder) / "logs" / "page_access.log").read_text()
        self.assertNotIn("secret-token", log)
        self.assertIn("/accounts/reset/[hidden]/", log)
        self.assertIn("/accounts/reset/done/", log)


class CommentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ann = User.objects.create_user("ann-login", password=PASSWORD)
        cls.post = BlogPost.objects.create(title="A post", slug="a-post",
                                           status=BlogPost.Status.PUBLISHED, published_at=timezone.now())
        cls.url = reverse("post-details", args=["a-post"])

    def test_shows_the_display_name_and_never_the_username(self):
        Comment.objects.create(post=self.post, post_slug="a-post", post_title="A post", user=self.ann,
                               content="Hello there", is_approved=True)
        self.assertContains(self.client.get(self.url), "By Member on")
        Profile.objects.filter(user=self.ann).update(display_name="Ann <b>")
        page = self.client.get(self.url)
        self.assertContains(page, "By Ann &lt;b&gt; on")
        self.assertNotContains(page, "ann-login")

    def test_wait_and_daily_limit(self):
        self.client.force_login(self.ann)

        def send():
            return self.client.post(self.url, {"content": "A comment"}, follow=True)
        send()
        self.assertContains(send(), "Please wait a few seconds")
        for n in range(1, 21):
            with later(minutes=n):
                page = send()
        self.assertContains(page, "daily comment limit")
        self.assertEqual(Comment.objects.count(), 20)
        self.assertFalse(Comment.objects.filter(is_approved=True).exists())


class UserAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner", "owner@example.com", PASSWORD)
        cls.ann = User.objects.create_user("ann", "ann@example.com")

    def setUp(self):
        self.client.force_login(self.owner)

    def save(self, **changes):
        url = reverse("admin:auth_user_change", args=[self.ann.pk])
        data = {"username": "ann", "email": "ann@example.com", "is_active": "on",
                "date_joined_0": "2026-12-30", "date_joined_1": "12:00:00",
                "profile-TOTAL_FORMS": 1, "profile-INITIAL_FORMS": 1, "profile-0-id": self.ann.profile.pk,
                "profile-0-user": self.ann.pk, "profile-0-display_name": "", **changes}
        return self.client.post(url, data)

    def test_set_display_name_and_email(self):
        self.assertEqual(self.save(**{"profile-0-display_name": "Ann", "email": "b@example.com"}).status_code, 302)
        profile = Profile.objects.get(user=self.ann)
        self.assertEqual((profile.display_name, profile.email), ("Ann", "b@example.com"))

    def test_duplicate_email_is_explained(self):
        self.assertContains(self.save(email="OWNER@example.com"), "Another account already uses this email")

    def test_add_user_and_list_work(self):
        page = self.client.post(reverse("admin:auth_user_add"), {
            "username": "new", "usable_password": "true", "password1": PASSWORD, "password2": PASSWORD})
        self.assertEqual(page.status_code, 302)
        self.assertTrue(Profile.objects.filter(user__username="new").exists())
        self.assertContains(self.client.get(reverse("admin:auth_user_changelist")), "Display name")
