from django.db import migrations

USUAL_PLACES = [
    ("Austin", "America/Chicago"),
    ("London", "Europe/London"),
    ("India", "Asia/Kolkata"),
    ("Sydney", "Australia/Sydney"),
]


def add_usual_places(apps, schema_editor):
    """Start with the four usual places. They are ordinary rows: edit in the admin."""
    Participant = apps.get_model("scheduler", "Participant")
    if Participant.objects.exists():
        return
    for position, (label, iana_zone) in enumerate(USUAL_PLACES, start=1):
        Participant.objects.create(
            label=label, iana_zone=iana_zone, sort_order=position * 10
        )


class Migration(migrations.Migration):

    dependencies = [("scheduler", "0001_initial")]

    operations = [migrations.RunPython(add_usual_places, migrations.RunPython.noop)]
