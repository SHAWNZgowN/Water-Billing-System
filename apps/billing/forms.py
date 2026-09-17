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
