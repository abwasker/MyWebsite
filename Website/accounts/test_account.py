import re
import tempfile
from importlib import import_module
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group, User
from django.contrib.contenttypes.models import ContentType
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from blog.models import BlogPost, Comment
from learning.models import LearningPath, Note, UserNote
from practice.models import PracticeAttempt

from .models import Profile

PASSWORD = "a-long-enough-passphrase"
NEW = "another-long-passphrase"
BROKEN_MAIL = override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
                                EMAIL_HOST="127.0.0.1", EMAIL_PORT=1)


class AccountCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.ann = User.objects.create_user("ann", "ann@example.com", PASSWORD)
        Profile.objects.filter(user=cls.ann).update(display_name="Ann")
        cls.url = reverse("my-account")

    def setUp(self):
        self.client.force_login(self.ann)

    def send(self, action, **data):
        return self.client.post(self.url, {"action": action, **data}, follow=True)

    def fresh(self):
        return User.objects.get(pk=self.ann.pk)


class FriendsAndFamilyTests(TestCase):
    """The access table in the V2 scope, §6."""

    def test_the_group_opens_two_tools_and_not_listening(self):
        path = LearningPath.objects.create(slug="demo", title="Demo", is_public=True, moc_filename="Demo MOC")
        ann = User.objects.create_user("ann")
        ann.groups.add(Group.objects.get(name="Friends and family"))
        self.assertEqual(ann.get_all_permissions(), {"scheduler.view_dashboard", "learning.view_study_layer"})
        self.client.force_login(ann)
        self.assertEqual(self.client.get(reverse("scheduler-home")).status_code, 200)
        self.assertEqual(self.client.get(reverse("learning-dashboard", args=[path.slug])).status_code, 200)
        self.assertEqual(self.client.get(reverse("listening-home")).status_code, 403)
        tools = self.client.get(reverse("tools"))
        self.assertContains(tools, "Meeting Times")
        self.assertNotContains(tools, "Listening")

    def test_an_account_outside_the_group_gets_neither(self):
        self.client.force_login(User.objects.create_user("bob"))
        self.assertEqual(self.client.get(reverse("scheduler-home")).status_code, 403)

    def test_migration_adds_to_a_group_that_already_exists(self):
        """Production made the group when the first guest joined."""
        group = Group.objects.get(name="Friends and family")
        group.permissions.clear()
        import_module("accounts.migrations.0004_friends_and_family_access").grant(apps, None)
        self.assertEqual(group.permissions.count(), 2)


class PageTests(AccountCase):
    def test_login_is_required(self):
        self.client.logout()
        for name in ("my-account", "delete-account"):
            self.assertRedirects(self.client.get(reverse(name)), f"{reverse('login')}?next={reverse(name)}")

    def test_menu_links_here_only_when_logged_in(self):
        self.assertContains(self.client.get(reverse("about")), f'href="{self.url}"')
        self.client.logout()
        self.assertNotContains(self.client.get(reverse("about")), f'href="{self.url}"')

    def test_djangos_own_password_page_leads_here(self):
        self.assertRedirects(self.client.get("/accounts/password_change/"), self.url)

    def test_display_name(self):
        self.send("name", display_name="Annie")
        self.assertEqual(self.fresh().profile.display_name, "Annie")
        self.assertIn("display_name", self.send("name", display_name=" ").context["name_form"].errors)
        self.assertEqual(self.fresh().profile.display_name, "Annie")

    def test_change_password_keeps_this_browser_and_ends_others(self):
        other = self.client_class()
        other.force_login(self.ann)
        page = self.send("password", current_password=PASSWORD, new_password1=NEW, new_password2=NEW)
        self.assertContains(page, "Password changed")
        self.assertTrue(self.fresh().check_password(NEW))
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(other.get(self.url).status_code, 302)

    def test_every_change_needs_the_current_password_and_guesses_are_limited(self):
        attempts = [("password", {"new_password1": NEW, "new_password2": NEW}), ("email", {"new_email": "n@example.com"})]
        for action, data in attempts:
            page = self.send(action, current_password="wrong", **data)
            self.assertIn("isn&#x27;t your current password", str(page.context[f"{action}_form"].errors))
        for _ in range(3):
            self.client.post(reverse("delete-account"), {"current_password": "wrong"})
        # The guesses above were spread over all three, and count together.
        page = self.send("password", current_password=PASSWORD, new_password1=NEW, new_password2=NEW)
        self.assertIn("Too many tries", str(page.context["password_form"].errors))
        self.assertTrue(self.fresh().check_password(PASSWORD))
        self.assertEqual(mail.outbox, [])


class ChangeEmailTests(AccountCase):
    def ask(self, new_email="New@Example.com"):
        return self.send("email", new_email=new_email, current_password=PASSWORD)

    def link(self):
        return re.search(r"http://testserver(/accounts/email/\S+)", mail.outbox[-1].body).group(1)

    def test_changes_only_after_the_new_address_confirms(self):
        page = self.ask()
        self.assertContains(page, "Confirm your new email address for A Notion To Ponder")  # what to look for
        warning, confirm = mail.outbox
        self.assertEqual((warning.to, confirm.to), (["ann@example.com"], ["new@example.com"]))
        self.assertNotIn("/accounts/email/", warning.body)
        self.assertIn("new@example.com", warning.body)
        self.client.get(self.link())  # opening it is not enough
        self.assertEqual(self.fresh().email, "ann@example.com")

        stranger_browser = self.client_class()
        self.assertContains(stranger_browser.get(self.link()), "Confirm Your New Email")
        stranger_browser.post(self.link())
        self.assertEqual((self.fresh().email, self.fresh().profile.email), ("new@example.com",) * 2)
        self.assertContains(self.client.post(self.link()), "No Longer Works")

    def test_resetting_the_password_cancels_it(self):
        self.ask()
        self.ann.set_password(NEW)
        self.ann.save()
        self.client.post(self.link())
        self.assertEqual(self.fresh().email, "ann@example.com")

    def test_link_expires_and_cannot_be_edited(self):
        self.ask()
        link = self.link()
        self.assertContains(self.client.get(link[:-3] + "xx/"), "No Longer Works")
        with mock.patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 25 * 3600):
            self.assertContains(self.client.get(link), "No Longer Works")

    def test_address_taken_before_or_after_asking(self):
        User.objects.create_user("bob", "bob@example.com")
        self.assertContains(self.ask("BOB@example.com"), "Another account already uses")
        self.assertContains(self.ask("ANN@example.com"), "already your email address")
        self.assertEqual(mail.outbox, [])
        self.ask()
        User.objects.create_user("cat", "new@example.com")
        self.assertContains(self.client.post(self.link()), "No Longer Works")

    def test_limited(self):
        for n in range(5):
            self.ask(f"n{n}@example.com")
        self.assertContains(self.ask("n9@example.com"), "Too many email changes")
        self.assertEqual(len(mail.outbox), 10)

    def test_a_failed_email_is_reported(self):
        with BROKEN_MAIL, self.assertLogs("accounts.email_change", "ERROR"):
            self.assertContains(self.ask(), "could not be sent")

    def test_link_is_not_logged(self):
        with tempfile.TemporaryDirectory() as folder:
            with override_settings(BASE_DIR=Path(folder)):
                self.client_class().get("/accounts/email/secret-token/")
            log = (Path(folder) / "logs" / "page_access.log").read_text()
        self.assertIn("/accounts/email/[hidden]/", log)
        self.assertNotIn("secret-token", log)


class DeleteAccountTests(AccountCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.owner = User.objects.create_superuser("owner", "owner@example.com", PASSWORD)
        post = BlogPost.objects.create(title="A post", slug="a-post", excerpt="e", markdown_body="b",
                                       status=BlogPost.Status.PUBLISHED, published_at=timezone.now())
        for text, approved in [("Kept words", True), ("Waiting words", False)]:
            Comment.objects.create(post=post, post_slug="a-post", post_title="A post", user=cls.ann,
                                   content=text, is_approved=approved)
        path = LearningPath.objects.create(slug="demo", title="Demo", is_public=True, moc_filename="Demo MOC")
        note = Note.objects.create(path=path, slug="n", title="N", kind=Note.Kind.CONCEPT)
        UserNote.objects.create(user=cls.ann, note=note, body_markdown="mine")
        cls.delete_url = reverse("delete-account")

    def delete(self, password=PASSWORD):
        return self.client.post(self.delete_url, {"current_password": password}, follow=True)

    def test_page_says_what_is_kept_and_deletes_nothing(self):
        page = self.client.get(self.delete_url)
        for text in ("Former member", "private backups", "can't be undone"):
            self.assertContains(page, text)
        self.assertTrue(User.objects.filter(username="ann").exists())

    def test_wrong_password_deletes_nothing(self):
        self.delete("wrong")
        self.assertTrue(User.objects.filter(username="ann").exists())

    def test_deletes_the_account_and_keeps_the_comments(self):
        other = self.client_class()
        other.force_login(self.ann)
        self.assertContains(self.delete(), "Your account has been deleted")
        self.assertFalse(User.objects.filter(username="ann").exists())
        self.assertFalse(UserNote.objects.exists() or Profile.objects.filter(email="ann@example.com").exists())
        for browser in (self.client, other):
            self.assertEqual(browser.get(self.url).status_code, 302)
        page = self.client.get(reverse("post-details", args=["a-post"]))
        self.assertContains(page, "By Former member on")
        self.assertContains(page, "Kept words")
        self.assertNotContains(page, "Waiting words")
        self.assertEqual(Comment.objects.filter(user=None).count(), 2)

    def test_everything_else_tied_to_a_user_is_deleted_with_them(self):
        """A new table that keeps rows must be named on the delete page first."""
        kept = {r.related_model for r in User._meta.related_objects if r.on_delete.__name__ != "CASCADE"}
        self.assertEqual(kept, {Comment})
        self.assertIn(PracticeAttempt, {r.related_model for r in User._meta.related_objects})

    def test_admin_history_forgets_their_name(self):
        admin = self.client_class()
        admin.force_login(self.owner)
        waiting = Comment.objects.get(content="Waiting words")
        admin.post(reverse("admin:blog_comment_change", args=[waiting.pk]), {
            "post": waiting.post_id, "post_slug": "a-post", "post_title": "A post", "user": self.ann.pk,
            "content": "Waiting words", "is_approved": "on"})
        for user in (self.ann, self.owner):
            LogEntry.objects.create(user=self.owner, content_type=ContentType.objects.get_for_model(User),
                                    object_id=user.pk, object_repr=user.username, action_flag=2,
                                    change_message=f"Changed {user.username}")
        self.assertEqual(LogEntry.objects.count(), 3)
        self.delete()
        self.assertEqual(sorted(LogEntry.objects.values_list("object_repr", "change_message")),
                         [("Former member", "")] * 2 + [("owner", "Changed owner")])

    def test_a_former_members_comment_can_still_be_managed_in_admin(self):
        self.delete()
        self.client.force_login(self.owner)
        comment = Comment.objects.get(content="Kept words")
        url = reverse("admin:blog_comment_change", args=[comment.pk])
        page = self.client.post(url, {"post": comment.post_id, "post_slug": "a-post", "post_title": "A post",
                                      "user": "", "content": "Edited", "is_approved": "on"})
        self.assertEqual(page.status_code, 302)
        self.client.post(reverse("admin:blog_comment_delete", args=[comment.pk]), {"post": "yes"})
        self.assertFalse(Comment.objects.filter(pk=comment.pk).exists())

    def test_the_owner_cannot_delete_their_own_account(self):
        self.client.force_login(self.owner)
        self.assertNotContains(self.client.get(self.url), self.delete_url)
        self.assertContains(self.delete(), "can&#x27;t be deleted here")
        self.assertTrue(User.objects.filter(username="owner").exists())
