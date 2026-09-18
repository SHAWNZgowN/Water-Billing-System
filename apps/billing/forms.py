from django import forms


class ReadingImportUploadForm(forms.Form):
    """Form for uploading an offline CSV meter-reading file."""

    file = forms.FileField(
        label="CSV File",
        help_text="Upload the monthly meter-reading CSV file (.csv).",
        widget=forms.FileInput(attrs={"accept": ".csv"}),
    )
    notes = forms.CharField(
        label="Notes / Remarks",
        required=False,
        widget=forms.Textarea(
            attrs={"rows": 3, "placeholder": "Optional import notes or route details"}
        ),
    )


class RejectReadingsForm(forms.Form):
    """Form for supervisor rejection reason when rejecting meter readings."""

    reason = forms.CharField(
        label="Rejection Reason",
        required=True,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Specify the reason this reading is unusable or rejected",
            }
        ),
        help_text="A clear reason is required to reject meter readings.",
    )


class GenerateBillsForm(forms.Form):
    """Form for selecting a monthly billing period to generate bills."""

    billing_period = forms.CharField(
        max_length=7,
        label="Billing Period",
        help_text="Enter billing period in YYYY-MM format (e.g. 2026-01).",
        widget=forms.TextInput(attrs={"placeholder": "YYYY-MM"}),
    )

    def clean_billing_period(self):
        period = self.cleaned_data["billing_period"].strip()
        import re

        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", period):
            raise forms.ValidationError("Billing period must be in YYYY-MM format.")
        return period
