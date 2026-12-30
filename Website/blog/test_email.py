"""Outgoing email settings, and the password reset pages that depend on them."""

import json
import os
import re
import subprocess
import sys

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse


class EmailSettingsTests(SimpleTestCase):
    """Settings are read once, at startup, so each case starts its own process."""

    def load(self, **env):
        code = (
            "import json; from django.conf import settings as s; print(json.dumps("
            "[s.EMAIL_BACKEND, s.EMAIL_HOST_PASSWORD, s.DEFAULT_FROM_EMAIL,"
            " s.LOGGING.get('loggers', {}).get('django', {}).get('handlers')]))"
        )
        values = {"DJANGO_SETTINGS_MODULE": "Website.settings", "SECRET_KEY": "test-only",
                  "DB_ENGINE": "", "EMAIL_HOST_USER": "", "EMAIL_HOST_PASSWORD": "", **env}
        done = subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, check=True,
                              env={**os.environ, **values}, capture_output=True, text=True)
        return json.loads(done.stdout)

    def test_local_development_prints_emails(self):
        self.assertIn("console", self.load(DJANGO_DEBUG="True")[0])

    def test_production_never_prints_emails_even_when_unconfigured(self):
        backend, _, _, handlers = self.load(DJANGO_DEBUG="False")
        self.assertIn("smtp", backend)
        self.assertEqual(handlers, ["stderr"])  # so a failed send is visible

    def test_configured(self):
        backend, password, sender, _ = self.load(
            DJANGO_DEBUG="False", EMAIL_HOST_USER="site@example.com", EMAIL_HOST_PASSWORD="ab cd ef")
        self.assertIn("smtp", backend)
        self.assertEqual(password, "abcdef")
        self.assertEqual(sender, "A Notion To Ponder <site@example.com>")


class PasswordResetTests(TestCase):
    NEW = "a-brand-new-passphrase"

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("reader", "reader@example.com", "the-old-passphrase")

    def ask(self, email="reader@example.com"):
        return self.client.post(reverse("password_reset"), {"email": email}, follow=True)

    def link(self):
        return re.search(r"http://testserver(/\S+)", mail.outbox[-1].body).group(1)

    def test_login_page_links_to_reset(self):
        self.assertContains(self.client.get(reverse("login")), f'href="{reverse("password_reset")}"')

    def test_whole_path(self):
        self.assertTemplateUsed(self.ask(), "registration/password_reset_done.html")
        message = mail.outbox[0]
        self.assertEqual(message.to, ["reader@example.com"])
        self.assertEqual(message.subject, "Reset your A Notion To Ponder password")
        self.assertIn("reader", message.body)

        link = self.link()
        form = self.client.get(link, follow=True)
        self.assertContains(form, "Choose a New Password")
        self.assertContains(form, "auth-card")  # this site's page, not Django admin's
        done = self.client.post(form.request["PATH_INFO"],
                                {"new_password1": self.NEW, "new_password2": self.NEW}, follow=True)
        self.assertContains(done, "Password Changed")
        self.assertFalse(self.client.login(username="reader", password="the-old-passphrase"))
        self.assertTrue(self.client.login(username="reader", password=self.NEW))
        # One use only.
        self.assertContains(self.client.get(link, follow=True), "This Link No Longer Works")

    def test_mismatched_and_weak_passwords_are_explained(self):
        self.ask()
        path = self.client.get(self.link(), follow=True).request["PATH_INFO"]
        for first, second in [(self.NEW, "different-passphrase"), ("password", "password")]:
            page = self.client.post(path, {"new_password1": first, "new_password2": second})
            self.assertContains(page, "errorlist")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("the-old-passphrase"))

    def test_unknown_address_gets_the_same_page_and_no_email(self):
        known = self.ask().content
        unknown = self.ask("stranger@example.com").content
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(known, unknown)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
                       EMAIL_HOST="127.0.0.1", EMAIL_PORT=1)
    def test_failed_send_is_logged_and_does_not_break_the_page(self):
        with self.assertLogs("django.contrib.auth", "ERROR") as logs:
            response = self.ask()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("reader@example.com", "".join(logs.output))
