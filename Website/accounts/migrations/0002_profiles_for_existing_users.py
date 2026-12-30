from django.db import migrations


def create_profiles(apps, schema_editor):
    User = apps.get_model("auth", "User")
    Profile = apps.get_model("accounts", "Profile")
    seen = {}
    for user in User.objects.order_by("pk"):
        email = (user.email or "").strip().lower() or None
        if email and email in seen:
            raise RuntimeError(
                f"Users {seen[email]} and {user.pk} share an email address. "
                "Change one in /admin/, then run migrate again.")
        seen[email] = user.pk
        Profile.objects.get_or_create(user=user, defaults={"email": email})


class Migration(migrations.Migration):
    dependencies = [("accounts", "0001_initial")]
    operations = [migrations.RunPython(create_profiles, migrations.RunPython.noop)]
