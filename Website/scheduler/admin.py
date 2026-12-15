import zoneinfo

from django import forms
from django.contrib import admin

from .models import Participant


class ParticipantForm(forms.ModelForm):
    """Picks the zone from a list, so an abbreviation cannot be typed at all."""

    iana_zone = forms.ChoiceField(
        label="Timezone",
        choices=lambda: [(z, z) for z in sorted(zoneinfo.available_timezones())],
        help_text="Austin is America/Chicago.",
    )

    class Meta:
        model = Participant
        fields = ["label", "iana_zone", "is_default", "sort_order", "is_active"]


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    form = ParticipantForm
    list_display = ["label", "iana_zone", "is_default", "sort_order", "is_active"]
    list_editable = ["is_default", "sort_order", "is_active"]
