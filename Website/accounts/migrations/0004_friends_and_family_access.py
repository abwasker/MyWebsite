from django.contrib.auth.management import create_permissions
from django.db import migrations

# The access table in the V2 scope, §6. Listening is left out on purpose.
GROUP = "Friends and family"
ACCESS = [("scheduler", "view_dashboard"), ("learning", "view_study_layer")]


def grant(apps, schema_editor):
    """Once, here, so that later changes made in /admin/ are never undone."""
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    group, _ = Group.objects.get_or_create(name=GROUP)
    for app_label, codename in ACCESS:
        # On a new database, permissions are created only after every migration
        # has run, so make sure these exist now.
        config = apps.get_app_config(app_label)
        config.models_module = True
        create_permissions(config, apps=apps, verbosity=0)
        config.models_module = None
        group.permissions.add(Permission.objects.get(content_type__app_label=app_label, codename=codename))


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_invitation"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
        ("learning", "0002_learningpath_moc_filename"),
        ("scheduler", "0002_usual_places"),
    ]
    operations = [migrations.RunPython(grant, migrations.RunPython.noop)]
