import datetime

from django import forms

from .convert import CLOCK_12, CLOCK_24


class MeetingForm(forms.Form):
    """Validation only; the template writes the inputs itself."""

    # Bounded so a mistyped year gives a message, not an overflow.
    date = forms.DateField(
        error_messages={"required": "Pick a date.", "invalid": "Pick a valid date."}
    )
    time = forms.TimeField(
        error_messages={"required": "Pick a time.", "invalid": "Pick a valid time."}
    )
    zone = forms.ChoiceField()
    clock = forms.ChoiceField(choices=[(CLOCK_12, "12-hour"), (CLOCK_24, "24-hour")])

    def __init__(self, *args, zones, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["zone"].choices = zones

    def clean_date(self):
        value = self.cleaned_data["date"]
        if not datetime.date(2000, 1, 1) <= value <= datetime.date(2100, 12, 31):
            raise forms.ValidationError("Pick a date between 2000 and 2100.")
        return value

    def clean_time(self):
        return self.cleaned_data["time"].replace(second=0, microsecond=0)
